# ==============================================================================
# 🧪 《PythAPCS123》單元 11-4：變數作用域：區域變數與同名遮蔽 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_11_4.py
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
NOTEBOOK_FILE = "PythAPCS123_11-4_variable_scope_local_and_shadowing.ipynb"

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



def auto_grade_unit_11_4(env=None):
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
        "# [3] Code 填空題 11.4.1",
        "# [4] Code 練習題 11.4.1",
        "# [5] Code 挑戰題 11.4.1",
        "# [3] Code 填空題 11.4.2",
        "# [4] Code 練習題 11.4.2",
        "# [5] Code 挑戰題 11.4.2",
        "# [3] Code 填空題 11.4.3",
        "# [4] Code 練習題 11.4.3",
        "# [5] Code 挑戰題 11.4.3",
        "# [3] Code 填空題 11.4.4",
        "# [4] Code 練習題 11.4.4",
        "# [5] Code 挑戰題 11.4.4",
        "# [3] Code 填空題 11.4.5",
        "# [4] Code 練習題 11.4.5",
        "# [5] Code 挑戰題 11.4.5",
        "# [3] Code 填空題 11.4.6",
        "# [4] Code 練習題 11.4.6",
        "# [5] Code 挑戰題 11.4.6",
    )

    def _chk_1141_demo():
        c = _find_demo_cell(lambda x: "demo_create_secret" in x["top_names"])
        if c is None:
            return False, "請執行 11-4-1 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_token") == "PASSWORD_999":
            return True, "11-4-1 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1141_fill():
        c = _find_work_cell("# [3] Code 填空題 11.4.1", lambda x: "get_triangle_area" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-4-1 填空題作答（get_triangle_area）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("get_triangle_area")) or ns.get("out_ar") != 30.0:
            return False, f"請補齊 return triangle_area（{err or ns.get('out_ar')}）"
        for args, exp in (((10, 6), 30.0), ((5, 4), 10.0), ((3, 3), 4.5)):
            ok2, ret, _o, _e = _call_fn(ns["get_triangle_area"], *args)
            if not ok2 or ret != exp:
                return False, f"get_triangle_area{args} 應回傳 {exp}"
        return True, "11-4-1 填空通過！"

    def _chk_1141_prac():
        c = _find_work_cell("# [4] Code 練習題 11.4.1", lambda x: "format_currency" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-4-1 練習題作答（format_currency）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("format_currency")):
            return False, f"請定義 format_currency(amount)（{err or '找不到函數'}）"
        for val, exps in ((1250, ("$1250", "$1,250")), (88000, ("$88000", "$88,000")), (50, ("$50",))):
            ok2, ret, _o, _e = _call_fn(ns["format_currency"], val)
            if not ok2 or ret not in exps:
                return False, f"format_currency({val}) 應回傳 {exps[0]!r} 或千分位格式"
        return True, "11-4-1 練習通過！"

    def _chk_1141_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.4.1", lambda x: "encode_pin" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-4-1 挑戰題作答（encode_pin）"
        fnode = _func_def_node(c["tree"], "encode_pin")
        live_body = ast.Module(body=_prune_dead_stmts(fnode.body), type_ignores=[]) if fnode is not None else None
        if live_body is None or not any(isinstance(n, ast.Assign) for n in ast.walk(live_body)):
            return False, "encode_pin 內部應使用區域變數記錄中間步驟（勿放死碼）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("encode_pin")):
            return False, f"函數執行失敗（{err}）"
        for s, exp in (("1234", "5432"), ("0123", "4321"), ("4567", "8765")):
            ok2, ret, _o, _e = _call_fn(ns["encode_pin"], s)
            if not ok2 or ret != exp:
                return False, f"encode_pin({s!r}) 應回傳 {exp!r}"
        return True, "11-4-1 挑戰通過！"

    def _chk_1142_demo():
        c = _find_demo_cell(lambda x: "simulate_round" in x["top_names"])
        if c is None:
            return False, "請執行 11-4-2 範例格"
        ok, _ns, out, err = _run_cell_sandbox(c["tree"])
        if ok and "第 1 回合" in out and "第 3 回合" in out:
            return True, "11-4-2 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1142_fill():
        c = _find_work_cell("# [3] Code 填空題 11.4.2", lambda x: "greet_guest" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-4-2 填空題作答（greet_guest）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("greet_guest")) or ns.get("msg1114") != "歡迎尊貴的賓客：王小明！" or "message" in ns:
            return False, f"請補齊 return message 且勿將區域變數宣告於全域（{err or ns.get('msg1114')}）"
        ok2, ret, _o, _e = _call_fn(ns["greet_guest"], "小華")
        if ok2 and ret == "歡迎尊貴的賓客：小華！":
            return True, "11-4-2 填空通過！"
        return False, "呼叫 greet_guest('小華') 回傳值不符預期"

    def _chk_1142_prac():
        c = _find_work_cell("# [4] Code 練習題 11.4.2", lambda x: "calc_cart_total" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-4-2 練習題作答（calc_cart_total）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("calc_cart_total")):
            return False, f"請定義 calc_cart_total(prices, discount)（{err or '找不到函數'}）"
        for args, exp in ((([100, 200, 300], 50), 550), (([50, 40], 100), 0), (([10, 20], 0), 30), (([], 10), 0)):
            ok2, ret, _o, _e = _call_fn(ns["calc_cart_total"], *args)
            if not ok2 or ret != exp:
                return False, f"calc_cart_total{args} 應回傳 {exp}"
        return True, "11-4-2 練習通過！"

    def _chk_1142_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.4.2", lambda x: "memory_tracker" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-4-2 挑戰題作答（memory_tracker）"
        fnode = _func_def_node(c["tree"], "memory_tracker")
        live_body = ast.Module(body=_prune_dead_stmts(fnode.body), type_ignores=[]) if fnode is not None else None
        if live_body is None or not _has_call(live_body, "id"):
            return False, "memory_tracker 內部必須實際呼叫 id() 印出記憶體編號"
        ok, ns, out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("memory_tracker")):
            return False, f"函數執行失敗（{err}）"
        if len(_nonempty_lines(out)) < 3:
            return False, "請在主程式連續呼叫 memory_tracker 三次"
        seen_ids = []
        had_id = "id" in ns
        old_id = ns.get("id")
        def _spy_id(obj):
            v = id(obj)
            seen_ids.append(v)
            return v
        ns["id"] = _spy_id
        try:
            ok2, _r, o2, _e = _call_fn(ns["memory_tracker"], "T1")
        finally:
            if had_id:
                ns["id"] = old_id
            else:
                ns.pop("id", None)
        if ok2 and "T1" in o2 and len(seen_ids) >= 1 and any(str(v) in o2 for v in seen_ids):
            return True, "11-4-2 挑戰通過！"
        return False, "呼叫 memory_tracker('T1') 應實際呼叫 id() 並印出標籤 T1 與該真實記憶體編號"

    def _chk_1143_demo():
        c = _find_demo_cell(lambda x: "demo_enter_dungeon" in x["top_names"])
        if c is None:
            return False, "請執行 11-4-3 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_hrlvl") == 99 and ns.get("demo_s114") == "全域神級英雄":
            return True, "11-4-3 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1143_fill():
        c = _find_work_cell("# [3] Code 填空題 11.4.3", lambda x: "tax_free_shop" in x["top_names"] and "tax_rate" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-4-3 填空題作答（tax_free_shop / tax_rate）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("tax_free_shop")) or ns.get("dty_fr_prc") != 1000 or ns.get("tax_rate") != 0.05:
            return False, f"請在 tax_free_shop 內設區域 tax_rate = 0.0 且不影響外部 0.05（{err or ns.get('tax_rate')}）"
        ok2, ret, _o, _e = _call_fn(ns["tax_free_shop"], 500)
        if ok2 and ret == 500 and ns.get("tax_rate") == 0.05:
            return True, "11-4-3 填空通過！"
        return False, "呼叫 tax_free_shop(500) 應回傳 500 且全域 tax_rate 維持 0.05"

    def _chk_1143_prac():
        c = _find_work_cell("# [4] Code 練習題 11.4.3", lambda x: "calc_group_score" in x["top_names"] and "score" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-4-3 練習題作答（calc_group_score / score）"
        fnode = _func_def_node(c["tree"], "calc_group_score")
        live_body = ast.Module(body=_prune_dead_stmts(fnode.body), type_ignores=[]) if fnode is not None else None
        has_local_score = live_body is not None and any(
            isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "score" for t in n.targets)
            for n in ast.walk(live_body)
        )
        if not has_local_score:
            return False, "calc_group_score 內部應實際宣告同名區域變數 score"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("calc_group_score")) or ns.get("score") != 100:
            return False, f"全域變數 score 應保持為 100（{err or ns.get('score')}）"
        ok1, r1, _o1, _e1 = _call_fn(ns["calc_group_score"], 50, 20)
        ok2, r2, _o2, _e2 = _call_fn(ns["calc_group_score"], 80, 15)
        if ok1 and ok2 and r1 == 70 and r2 == 95 and ns.get("score") == 100:
            return True, "11-4-3 練習通過！"
        return False, "calc_group_score 回傳值或全域 score 保持不變檢查未通過"

    def _chk_1143_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.4.3", lambda x: "scope_tag" in x["top_names"] and "func1" in x["top_names"] and "func2" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-4-3 挑戰題作答（scope_tag / func1 / func2）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or ns.get("scope_tag") != "A (Global)" or not callable(ns.get("func1")) or not callable(ns.get("func2")):
            return False, f"請定義 scope_tag='A (Global)'、func1() 與 func2()（{err or ns.get('scope_tag')}）"
        ok1, _r1, o1, _e1 = _call_fn(ns["func1"])
        ok2, _r2, o2, _e2 = _call_fn(ns["func2"])
        if ok1 and ok2 and "B (Func1)" in o1 and "C (Func2)" in o2 and ns.get("scope_tag") == "A (Global)":
            return True, "11-4-3 挑戰通過！"
        return False, "func1/func2 應分別印出 B (Func1) 與 C (Func2) 且不改動全域 scope_tag"

    def _chk_1144_demo():
        c = _find_demo_cell(lambda x: "demo_calculate_circle_properties" in x["top_names"])
        if c is None:
            return False, "請執行 11-4-4 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and isinstance(ns.get("demo_c"), (int, float)) and abs(ns["demo_c"] - 62.8318) < 1e-2:
            return True, "11-4-4 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1144_fill():
        c = _find_work_cell("# [3] Code 填空題 11.4.4", lambda x: "check_pass" in x["top_names"] and "PSS_STND" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-4-4 填空題作答（check_pass / PSS_STND）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("check_pass")) or "PSS_STND" not in ns:
            return False, f"請保留全域常數 PSS_STND 並於 check_pass 唯讀引用（{err or '缺少必要名稱'}）"
        for s, exp in ((75, True), (60, True), (59, False)):
            ok2, ret, _o, _e = _call_fn(ns["check_pass"], s)
            if not ok2 or ret is not exp:
                return False, f"PSS_STND=60 時 check_pass({s}) 應回傳 {exp}"
        ns["PSS_STND"] = 80
        ok3, r3, _o3, _e3 = _call_fn(ns["check_pass"], 75)
        ok4, r4, _o4, _e4 = _call_fn(ns["check_pass"], 80)
        if ok3 and ok4 and r3 is False and r4 is True:
            return True, "11-4-4 填空通過！"
        return False, "check_pass 必須唯讀引用全域變數 PSS_STND，不可寫死 60"

    def _chk_1144_prac():
        c = _find_work_cell("# [4] Code 練習題 11.4.4", lambda x: "exchange_to_twd" in x["top_names"] and "USD_TO_TWD" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-4-4 練習題作答（exchange_to_twd / USD_TO_TWD）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("exchange_to_twd")) or "USD_TO_TWD" not in ns:
            return False, f"請定義 USD_TO_TWD 與 exchange_to_twd(usd_amount)（{err or '缺少必要名稱'}）"
        for u, exp in ((50, 1600), (125, 4000)):
            ok2, ret, _o, _e = _call_fn(ns["exchange_to_twd"], u)
            if not ok2 or type(ret) is not int or ret != exp:
                return False, f"USD_TO_TWD=32.0 時 exchange_to_twd({u}) 應回傳整數 {exp}"
        ns["USD_TO_TWD"] = 30.0
        ok3, r3, _o3, _e3 = _call_fn(ns["exchange_to_twd"], 10)
        if ok3 and type(r3) is int and r3 == 300:
            return True, "11-4-4 練習通過！"
        return False, "exchange_to_twd 必須唯讀引用全域常數 USD_TO_TWD，不可寫死 32"

    def _chk_1144_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.4.4", lambda x: "get_neighbors" in x["top_names"] and "DIRS" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-4-4 挑戰題作答（get_neighbors / DIRS）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("get_neighbors")) or "DIRS" not in ns:
            return False, f"請定義 DIRS 與 get_neighbors(r, c)（{err or '缺少必要名稱'}）"
        ok1, r1, _o1, _e1 = _call_fn(ns["get_neighbors"], 5, 5)
        ok2, r2, _o2, _e2 = _call_fn(ns["get_neighbors"], 0, 0)
        if not (ok1 and ok2 and isinstance(r1, list) and isinstance(r2, list)):
            return False, "get_neighbors 應回傳包含 4 個座標元組的串列"
        if set(r1) != {(4, 5), (6, 5), (5, 4), (5, 6)} or set(r2) != {(-1, 0), (1, 0), (0, -1), (0, 1)}:
            return False, "get_neighbors(5,5) 或 (0,0) 回傳之鄰居座標不正確"
        ns["DIRS"] = [(1, 1)]
        ok3, r3, _o3, _e3 = _call_fn(ns["get_neighbors"], 2, 3)
        if ok3 and r3 == [(3, 4)]:
            return True, "11-4-4 挑戰通過！"
        return False, "get_neighbors 必須唯讀走訪全域常數 DIRS"

    def _chk_1145_demo():
        c = _find_demo_cell(lambda x: "demo_bad_increment" in x["top_names"] and "demo_good_increment" in x["top_names"])
        if c is None:
            return False, "請執行 11-4-5 範例格"
        ok, ns, out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_cntr") == 2 and "抓到經典錯誤" in out:
            return True, "11-4-5 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1145_fill():
        c = _find_work_cell("# [3] Code 填空題 11.4.5", lambda x: "accumulate_points" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-4-5 填空題作答（accumulate_points）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("accumulate_points")) or ns.get("my_points") != 100:
            return False, f"請補齊 return new_pts（{err or ns.get('my_points')}）"
        for args, exp in (((50, 30), 80), ((0, 15), 15), ((10, -3), 7)):
            ok2, ret, _o, _e = _call_fn(ns["accumulate_points"], *args)
            if not ok2 or ret != exp:
                return False, f"accumulate_points{args} 應回傳 {exp}"
        return True, "11-4-5 填空通過！"

    def _chk_1145_prac():
        c = _find_work_cell("# [4] Code 練習題 11.4.5", lambda x: "append_log" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-4-5 練習題作答（append_log）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("append_log")):
            return False, f"請定義 append_log(current_log, new_msg)（{err or '找不到函數'}）"
        for args, exp in ((("", "啟動"), "啟動"), (("啟動", "檢查連線"), "啟動 -> 檢查連線"), (("第一步", "第二步"), "第一步 -> 第二步")):
            ok2, ret, _o, _e = _call_fn(ns["append_log"], *args)
            if not ok2 or ret != exp:
                return False, f"append_log{args} 應回傳 {exp!r}"
        return True, "11-4-5 練習通過！"

    def _chk_1145_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.4.5", lambda x: any(isinstance(n, ast.Try) for n in ast.walk(x["tree"])) and "UnboundLocalError" in x["unparsed"])
        if c is None:
            return False, "尚未找到 11-4-5 挑戰題作答（需用 try-except 重現 UnboundLocalError 並附上重構版與說明註解）"
        ok, _ns, _out, err, _steps, cell_cc, seen_exc = _run_cell_sandbox_traced(c["tree"])
        if not ok:
            return False, f"請用 try-except UnboundLocalError 包裝錯誤示範，避免儲存格崩潰（{err}）"
        called = {k for k, v in cell_cc.items() if v >= 1}
        live = _prune_dead_tree(c["tree"], called_funcs=called)
        if not any(isinstance(n, ast.Try) for n in ast.walk(live)):
            return False, "請在模組層或實際執行的函數中使用 try-except UnboundLocalError 包裝錯誤示範（勿置於 if False 等死碼）"
        if UnboundLocalError not in seen_exc:
            return False, "程式執行時必須實際觸發並捕獲一次 UnboundLocalError"
        # 計算說明註解長度（扣除題幹註解 # === 與任務說明）
        raw_cm = []
        past_header = False
        for ln in c["src"].splitlines():
            s = ln.strip()
            if s.startswith("# 請在下方撰寫"):
                past_header = True
                continue
            if past_header and s.startswith("#"):
                raw_cm.append(s.lstrip("#").strip())
        cm_text = re.sub(r"\s+", "", "".join(raw_cm))
        if len(cm_text) < 50 or len(set(cm_text)) < 10:
            return False, "請在「請在下方撰寫」之後附上自己的話解釋原因（至少 50 字且相異字元至少 10 個）"
        has_fix_fn = any(
            isinstance(n, ast.FunctionDef)
            and any(isinstance(sub, (ast.Global, ast.Return)) for sub in ast.walk(ast.Module(body=_prune_dead_stmts(n.body), type_ignores=[])))
            for n in ast.walk(c["tree"])
        )
        if not has_fix_fn:
            return False, "請一併撰寫正確重構版函數（使用參數進 return 出，或 global）"
        return True, "11-4-5 挑戰通過！"

    def _chk_1146_demo():
        c = _find_demo_cell(lambda x: "demo_good_calc_average" in x["top_names"])
        if c is None:
            return False, "請執行 11-4-6 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("demo_good_calc_average")):
            return False, f"範例執行錯誤：{err}"
        ok1, r1, _o1, _e1 = _call_fn(ns["demo_good_calc_average"], [100, 80])
        ok2, r2, _o2, _e2 = _call_fn(ns["demo_good_calc_average"], [])
        if ok1 and ok2 and r1 == 90.0 and r2 == 0.0:
            return True, "11-4-6 範例已執行通過！"
        return False, "範例執行結果不符預期"

    def _chk_1146_fill():
        c = _find_work_cell("# [3] Code 填空題 11.4.6", lambda x: "calc_perimeter" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-4-6 填空題作答（calc_perimeter）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("calc_perimeter")) or ns.get("rect1_p") != 30 or ns.get("rect2_p") != 56:
            return False, f"請定義 calc_perimeter(width, height) 並回傳 perimeter（{err or ns.get('rect1_p')}）"
        for args, exp in (((5, 3), 16), ((1, 1), 4)):
            ok2, ret, _o, _e = _call_fn(ns["calc_perimeter"], *args)
            if not ok2 or ret != exp:
                return False, f"calc_perimeter{args} 應回傳 {exp}"
        return True, "11-4-6 填空通過！"

    def _chk_1146_prac():
        c = _find_work_cell("# [4] Code 練習題 11.4.6", lambda x: "manhattan_distance" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-4-6 練習題作答（manhattan_distance）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("manhattan_distance")):
            return False, f"請定義 manhattan_distance(p1, p2)（{err or '找不到函數'}）"
        for args, exp in ((((0, 0), (3, 4)), 7), (((10, 20), (15, 8)), 17), (((-2, -3), (4, 5)), 14)):
            ok2, ret, _o, _e = _call_fn(ns["manhattan_distance"], *args)
            if not ok2 or type(ret) is not int or ret != exp:
                return False, f"manhattan_distance{args} 應回傳整數 {exp}"
        return True, "11-4-6 練習通過！"

    def _chk_1146_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.4.6", lambda x: "is_leap_year" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-4-6 挑戰題作答（is_leap_year）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("is_leap_year")):
            return False, f"請定義 is_leap_year(year)（{err or '找不到函數'}）"
        for y, exp in ((2000, True), (2024, True), (2400, True), (1900, False), (2023, False), (2100, False)):
            ok2, ret, _o, _e = _call_fn(ns["is_leap_year"], y)
            if not ok2 or ret is not exp:
                return False, f"is_leap_year({y}) 應回傳 {exp}"
        return True, "11-4-6 挑戰通過！"

    test_cases = [
        ("11-4-1", "範例題", "區域變數隔離 demo_create_secret", 5, _chk_1141_demo, "請執行 11-4-1 範例格", ("demo_token",)),
        ("11-4-1", "填空題", "三角形面積 get_triangle_area", 5, _chk_1141_fill, "填入 return triangle_area", ("out_ar",)),
        ("11-4-1", "練習題", "金額格式化 format_currency", 5, _chk_1141_prac, "回傳帶有 $ 的格式化字串", ("format_currency",)),
        ("11-4-1", "挑戰題", "密碼加密 encode_pin", 5, _chk_1141_chal, "反轉後每位數字加 1 串接", ("encode_pin",)),
        ("11-4-2", "範例題", "生命週期驗證 simulate_round", 4, _chk_1142_demo, "請執行 11-4-2 範例格", ("simulate_round",)),
        ("11-4-2", "填空題", "問候訊息生命週期 greet_guest", 4, _chk_1142_fill, "填入 return message", ("msg1114",)),
        ("11-4-2", "練習題", "購物車小計 calc_cart_total(prices, discount)", 4, _chk_1142_prac, "總和扣折扣且最低為 0", ("calc_cart_total",)),
        ("11-4-2", "挑戰題", "記憶體追蹤 memory_tracker(tag)", 4, _chk_1142_chal, "印出 id(temp_list) 與 tag 三次", ("memory_tracker",)),
        ("11-4-3", "範例題", "同名遮蔽 demo_enter_dungeon", 4, _chk_1143_demo, "請執行 11-4-3 範例格", ("demo_hrlvl",)),
        ("11-4-3", "填空題", "免稅商店遮蔽 tax_free_shop", 4, _chk_1143_fill, "區域 tax_rate 填入 0.0", ("dty_fr_prc",)),
        ("11-4-3", "練習題", "同名遮蔽 calc_group_score", 4, _chk_1143_prac, "宣告區域 score 且不影響全域", ("score",)),
        ("11-4-3", "挑戰題", "雙層遮蔽 scope_tag / func1 / func2", 4, _chk_1143_chal, "func1/func2 各印區域標籤", ("scope_tag",)),
        ("11-4-4", "範例題", "唯讀全域常數 demo_calculate_circle_properties", 4, _chk_1144_demo, "請執行 11-4-4 範例格", ("demo_c",)),
        ("11-4-4", "填空題", "及格門檻 check_pass 與 PSS_STND", 4, _chk_1144_fill, "填入 PSS_STND", ("check_pass",)),
        ("11-4-4", "練習題", "匯率轉換 exchange_to_twd", 4, _chk_1144_prac, "唯讀引用 USD_TO_TWD 取整回傳", ("exchange_to_twd",)),
        ("11-4-4", "挑戰題", "四鄰居走訪 get_neighbors", 4, _chk_1144_chal, "唯讀走訪 DIRS 回傳四鄰居", ("get_neighbors",)),
        ("11-4-5", "範例題", "UnboundLocalError 範例", 4, _chk_1145_demo, "請執行 11-4-5 範例格", ("demo_cntr",)),
        ("11-4-5", "填空題", "參數進 return 出 accumulate_points", 4, _chk_1145_fill, "填入 return new_pts", ("my_points",)),
        ("11-4-5", "練習題", "日誌追加純函數 append_log", 4, _chk_1145_prac, "空字串回傳 new_msg 否則 -> 串接", ("append_log",)),
        ("11-4-5", "挑戰題", "UnboundLocalError 實驗與重構", 4, _chk_1145_chal, "try-except 示範＋說明註解＋重構函數", ()),
        ("11-4-6", "範例題", "純函數對比 demo_good_calc_average", 4, _chk_1146_demo, "請執行 11-4-6 範例格", ("demo_good_calc_average",)),
        ("11-4-6", "填空題", "矩形周長純函數 calc_perimeter", 4, _chk_1146_fill, "補齊 width, height 與 return perimeter", ("rect1_p",)),
        ("11-4-6", "練習題", "曼哈頓距離純函數 manhattan_distance", 4, _chk_1146_prac, "計算 p1 與 p2 之曼哈頓距離", ("manhattan_distance",)),
        ("11-4-6", "挑戰題", "閏年判定純函數 is_leap_year", 4, _chk_1146_chal, "依 400/100/4 規則回傳布林值", ("is_leap_year",)),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通區域作用域、遮蔽與純函數設計，考場零 WA！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，作用域觀念清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 11-4：變數作用域：區域變數與同名遮蔽 —— 自動評分報告")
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
        "unit": "11-4",
        "unit_title": "變數作用域：區域變數與同名遮蔽",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_11_4.py",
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
auto_grade_unit_11_4()

# ==============================================================================
# 🧪 《PythAPCS123》單元 12-9：內建二分搜尋模組：bisect 與數值區間查詢應用 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_12_9.py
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
NOTEBOOK_FILE = "PythAPCS123_12-9_bisect_module_and_range_queries.ipynb"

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


def auto_grade_unit_12_9(env=None):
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

    import io
    import copy
    import re
    import math
    import bisect as _real_bisect
    import types

    def _comment_lines(src):
        return "\n".join(
            ln.lstrip() for ln in src.splitlines() if ln.lstrip().startswith("#")
        )

    def _eval_static_bool(node):
        if isinstance(node, ast.Constant):
            return bool(node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            v = _eval_static_bool(node.operand)
            return None if v is None else (not v)
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                has_unknown = False
                for val in node.values:
                    b = _eval_static_bool(val)
                    if b is False:
                        return False
                    if b is None:
                        has_unknown = True
                return None if has_unknown else True
            if isinstance(node.op, ast.Or):
                has_unknown = False
                for val in node.values:
                    b = _eval_static_bool(val)
                    if b is True:
                        return True
                    if b is None:
                        has_unknown = True
                return None if has_unknown else False
        if isinstance(node, ast.Compare):
            if not isinstance(node.left, ast.Constant):
                return None
            left = node.left.value
            for op, comp in zip(node.ops, node.comparators):
                if not isinstance(comp, ast.Constant):
                    return None
                right = comp.value
                try:
                    if isinstance(op, ast.Eq):
                        ok = left == right
                    elif isinstance(op, ast.NotEq):
                        ok = left != right
                    elif isinstance(op, ast.Lt):
                        ok = left < right
                    elif isinstance(op, ast.LtE):
                        ok = left <= right
                    elif isinstance(op, ast.Gt):
                        ok = left > right
                    elif isinstance(op, ast.GtE):
                        ok = left >= right
                    elif isinstance(op, ast.Is):
                        ok = left is right
                    elif isinstance(op, ast.IsNot):
                        ok = left is not right
                    elif isinstance(op, ast.In):
                        ok = left in right
                    elif isinstance(op, ast.NotIn):
                        ok = left not in right
                    else:
                        return None
                except Exception:
                    return None
                if not ok:
                    return False
                left = right
            return True
        return None

    def _prune_dead_stmts(stmts, keep_defs=False):
        out = []
        for s in stmts:
            if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if keep_defs:
                    ns = copy.copy(s)
                    ns.body = _prune_dead_stmts(s.body, keep_defs=True)
                    out.append(ns)
                continue
            if isinstance(s, ast.If):
                bv = _eval_static_bool(s.test)
                if bv is False:
                    out.extend(_prune_dead_stmts(s.orelse, keep_defs=keep_defs))
                    continue
                if bv is True:
                    out.extend(_prune_dead_stmts(s.body, keep_defs=keep_defs))
                    continue
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body, keep_defs=keep_defs)
                ns.orelse = _prune_dead_stmts(s.orelse, keep_defs=keep_defs)
                out.append(ns)
                continue
            if isinstance(s, ast.While):
                if _eval_static_bool(s.test) is False:
                    out.extend(_prune_dead_stmts(s.orelse, keep_defs=keep_defs))
                    continue
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body, keep_defs=keep_defs)
                ns.orelse = _prune_dead_stmts(s.orelse, keep_defs=keep_defs)
                out.append(ns)
                continue
            if isinstance(s, (ast.For, ast.AsyncFor)):
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body, keep_defs=keep_defs)
                ns.orelse = _prune_dead_stmts(s.orelse, keep_defs=keep_defs)
                out.append(ns)
                continue
            if isinstance(s, (ast.With, ast.AsyncWith, ast.Try)):
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body, keep_defs=keep_defs)
                if isinstance(s, ast.Try):
                    new_handlers = []
                    for h in s.handlers:
                        nh = copy.copy(h)
                        nh.body = _prune_dead_stmts(h.body, keep_defs=keep_defs)
                        new_handlers.append(nh)
                    ns.handlers = new_handlers
                    ns.orelse = _prune_dead_stmts(s.orelse, keep_defs=keep_defs)
                    ns.finalbody = _prune_dead_stmts(s.finalbody, keep_defs=keep_defs)
                out.append(ns)
                continue
            out.append(s)
        return out

    def _prune_dead_tree(tree, keep_defs=False):
        if tree is None:
            return ast.Module(body=[], type_ignores=[])
        return ast.Module(body=_prune_dead_stmts(tree.body, keep_defs=keep_defs), type_ignores=[])

    class _StepLimitError(Exception):
        pass

    def _build_override_tree(tree, overrides):
        t = copy.deepcopy(tree)
        if not overrides:
            return t, set()
        applied = set()
        new_body = []
        for stmt in t.body:
            if isinstance(stmt, ast.Assert):
                continue
            if isinstance(stmt, ast.Assign):
                if (
                    len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], ast.Name)
                    and stmt.targets[0].id in overrides
                    and stmt.targets[0].id not in applied
                ):
                    k = stmt.targets[0].id
                    new_body.append(
                        ast.Assign(
                            targets=[ast.Name(id=k, ctx=ast.Store())],
                            value=ast.Name(id=f"__OVR_{k}__", ctx=ast.Load()),
                        )
                    )
                    applied.add(k)
                    continue
                if (
                    len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], (ast.Tuple, ast.List))
                    and isinstance(stmt.value, (ast.Tuple, ast.List))
                    and len(stmt.targets[0].elts) == len(stmt.value.elts)
                    and all(isinstance(e, ast.Name) for e in stmt.targets[0].elts)
                    and any(e.id in overrides and e.id not in applied for e in stmt.targets[0].elts)
                ):
                    new_elts = []
                    for tgt, orig_val in zip(stmt.targets[0].elts, stmt.value.elts):
                        if tgt.id in overrides and tgt.id not in applied:
                            new_elts.append(ast.Name(id=f"__OVR_{tgt.id}__", ctx=ast.Load()))
                            applied.add(tgt.id)
                        else:
                            new_elts.append(orig_val)
                    new_stmt = copy.deepcopy(stmt)
                    new_stmt.value = ast.Tuple(elts=new_elts, ctx=ast.Load())
                    new_body.append(new_stmt)
                    continue
            new_body.append(stmt)
        t.body = new_body
        ast.fix_missing_locations(t)
        return t, applied

    def _make_bisect_spy(log_list):
        mod = types.ModuleType("bisect")
        mod.__doc__ = _real_bisect.__doc__
        mod.__all__ = getattr(_real_bisect, "__all__", [])

        def _wrap(name):
            fn = getattr(_real_bisect, name)
            def _wrapped(a, x, *args, **kwargs):
                try:
                    ln = len(a)
                except Exception:
                    ln = -1
                res = fn(a, x, *args, **kwargs)
                log_list.append((name, ln, x, res))
                return res
            return _wrapped

        for nm in ("bisect", "bisect_left", "bisect_right", "insort", "insort_left", "insort_right"):
            if hasattr(_real_bisect, nm):
                setattr(mod, nm, _wrap(nm))
        return mod

    def _run_cell_sandbox(tree, overrides=None, pre_env=None, max_steps=50000, spy_id=False, spy_bisect=False):
        buf = io.StringIO()
        ovr_copy = copy.deepcopy(overrides) if overrides else None
        exec_tree, applied = _build_override_tree(tree, ovr_copy)

        def _fake_print(*args, sep=" ", end="\n", file=None, flush=False):
            buf.write(sep.join(str(a) for a in args) + end)

        def _fake_input(*args, **kwargs):
            raise EOFError("stdin blocked in grader sandbox")

        id_calls = []
        bisect_calls = []
        orig_id = id

        def _spy_id(obj):
            id_calls.append(orig_id(obj))
            return orig_id(obj)

        ns = {
            "__name__": "__main__",
            "print": _fake_print,
            "input": _fake_input,
        }
        if spy_bisect:
            ns["__bisect_log__"] = bisect_calls
        if pre_env:
            for k, v in pre_env.items():
                ns[k] = v
        if spy_id:
            ns["id"] = _spy_id
        if ovr_copy:
            for k, v in ovr_copy.items():
                ns[f"__OVR_{k}__"] = v

        steps = 0
        def _tracer(frame, event, arg):
            nonlocal steps
            if event == "line":
                steps += 1
                if steps > max_steps:
                    raise _StepLimitError("step limit exceeded")
            return _tracer

        old_trace = sys.gettrace()
        old_bisect = sys.modules.get("bisect")
        err = None
        try:
            if spy_bisect:
                sys.modules["bisect"] = _make_bisect_spy(bisect_calls)
            code = compile(exec_tree, "<student_cell>", "exec")
            sys.settrace(_tracer)
            exec(code, ns)
        except Exception as exc:
            err = exc
        finally:
            sys.settrace(old_trace)
            if spy_bisect:
                if old_bisect is None:
                    sys.modules.pop("bisect", None)
                else:
                    sys.modules["bisect"] = old_bisect

        out = buf.getvalue()
        trimmed = out[:-1] if out.endswith("\n") else out
        lines = trimmed.splitlines() if trimmed else []
        return {
            "ok": err is None,
            "env": ns,
            "out": out,
            "trimmed": trimmed,
            "lines": lines,
            "err": err,
            "steps": steps,
            "applied": applied,
            "id_calls": id_calls,
            "bisect_calls": bisect_calls,
        }

    def _call_fn_safe(fn, *args, max_steps=30000, spy_bisect=False):
        args_copy = copy.deepcopy(args)
        fn_globals = getattr(fn, "__globals__", None)
        bound_log = fn_globals.get("__bisect_log__") if isinstance(fn_globals, dict) else None
        bisect_calls = bound_log if (spy_bisect and isinstance(bound_log, list)) else []
        if spy_bisect and isinstance(bound_log, list):
            bisect_calls.clear()
        steps = 0

        def _tracer(frame, event, arg):
            nonlocal steps
            if event == "line":
                steps += 1
                if steps > max_steps:
                    raise _StepLimitError("step limit exceeded")
            return _tracer

        old_trace = sys.gettrace()
        old_bisect = sys.modules.get("bisect")
        try:
            if spy_bisect and bound_log is None:
                sys.modules["bisect"] = _make_bisect_spy(bisect_calls)
            sys.settrace(_tracer)
            ret = fn(*args_copy)
            return True, ret, None, steps, list(bisect_calls)
        except Exception as exc:
            return False, None, exc, steps, list(bisect_calls)
        finally:
            sys.settrace(old_trace)
            if spy_bisect and bound_log is None:
                if old_bisect is None:
                    sys.modules.pop("bisect", None)
                else:
                    sys.modules["bisect"] = old_bisect

    def _is_clean_output(res):
        if res["err"] is not None:
            return False
        t = res["trimmed"]
        if not t or t.startswith("\n") or t.endswith("\n"):
            return False
        return all(ln != "" and ln == ln.rstrip() for ln in t.split("\n"))

    def _is_demo_cell(cell):
        cm = _comment_lines(cell["src"])
        return cell["is_demo"] or ("# 範例 " in cm)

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

    def _get_live_calls(tree, keep_defs=False):
        lt = _prune_dead_tree(tree, keep_defs=keep_defs)
        return [n for n in ast.walk(lt) if isinstance(n, ast.Call)]

    def _has_live_call(tree, name, keep_defs=False):
        for c in _get_live_calls(tree, keep_defs=keep_defs):
            if isinstance(c.func, ast.Name) and c.func.id == name:
                return True
            if isinstance(c.func, ast.Attribute) and c.func.attr == name:
                return True
        return False

    def _has_live_method_call(tree, obj_name, method_name, keep_defs=False):
        for c in _get_live_calls(tree, keep_defs=keep_defs):
            if (
                isinstance(c.func, ast.Attribute)
                and isinstance(c.func.value, ast.Name)
                and c.func.value.id == obj_name
                and c.func.attr == method_name
            ):
                return True
        return False

    def _has_live_node(tree, node_type, keep_defs=False):
        lt = _prune_dead_tree(tree, keep_defs=keep_defs)
        return any(isinstance(n, node_type) for n in ast.walk(lt))

    def _has_live_import(tree, module_name):
        lt = _prune_dead_tree(tree, keep_defs=True)
        for n in ast.walk(lt):
            if isinstance(n, ast.Import) and any(a.name == module_name for a in n.names):
                return True
            if isinstance(n, ast.ImportFrom) and n.module == module_name:
                return True
        return False

    def _get_fn_def_node(tree, fn_name):
        for stmt in tree.body:
            if isinstance(stmt, ast.FunctionDef) and stmt.name == fn_name:
                return stmt
        return None

    def _has_bsearch_structure(node):
        """確認剪除死碼後具備活 while 迴圈與折半運算（// 2 或 >> 1）。"""
        if node is None:
            return False
        if isinstance(node, ast.FunctionDef):
            lt = ast.Module(body=_prune_dead_stmts(node.body, keep_defs=True), type_ignores=[])
        else:
            lt = _prune_dead_tree(node, keep_defs=True)
        has_while = any(isinstance(n, ast.While) for n in ast.walk(lt))
        has_half = any(
            isinstance(n, ast.BinOp)
            and isinstance(n.op, (ast.FloorDiv, ast.RShift))
            and isinstance(n.right, ast.Constant)
            and ((isinstance(n.op, ast.FloorDiv) and n.right.value == 2) or (isinstance(n.op, ast.RShift) and n.right.value == 1))
            for n in ast.walk(lt)
        )
        return has_while and has_half

    def _uses_forbidden_shortcut(node):
        """攔截手刻二分搜尋題偷用 bisect、.index、.count 或 in/not in 偷吃步。"""
        if node is None:
            return True
        if isinstance(node, ast.FunctionDef):
            lt = ast.Module(body=_prune_dead_stmts(node.body, keep_defs=True), type_ignores=[])
        else:
            lt = _prune_dead_tree(node, keep_defs=True)
        for n in ast.walk(lt):
            if isinstance(n, ast.Import) and any("bisect" in a.name for a in n.names):
                return True
            if isinstance(n, ast.ImportFrom) and n.module and "bisect" in n.module:
                return True
            if isinstance(n, ast.Call):
                if isinstance(n.func, ast.Name) and n.func.id in ("bisect", "bisect_left", "bisect_right", "insort"):
                    return True
                if isinstance(n.func, ast.Attribute) and n.func.attr in ("index", "count", "bisect", "bisect_left", "bisect_right"):
                    return True
            if isinstance(n, ast.Compare) and any(isinstance(op, (ast.In, ast.NotIn)) for op in n.ops):
                return True
        return False

    def _check_demo(pred, var_checks, out_checks=None):
        c = _find_demo_cell(pred)
        if c is None:
            return (False, "請先點擊此範例儲存格的 ▶ 播放鍵執行一次！")
        r = _run_cell_sandbox(c["tree"])
        if not r["ok"]:
            return (False, "範例儲存格執行時發生錯誤，請確認未修改範例程式碼後重新執行！")
        for k, fn in var_checks.items():
            if k not in r["env"] or not fn(r["env"][k]):
                return (False, "範例執行結果與預期不符，請勿修改範例變數後重新執行！")
        if out_checks:
            for sub in out_checks:
                if sub not in r["trimmed"]:
                    return (False, "範例輸出內容與預期不符，請勿修改範例程式碼後重新執行！")
        return (True, "已執行範例儲存格並驗證結果正確！")

    def _int_tokens(text):
        return [int(m) for m in re.findall(r"(?<![A-Za-z0-9_.])-?\d+(?![A-Za-z0-9_.])", text)]

    def _is_int(v):
        return type(v) is int

    def _is_num(v):
        return type(v) in (int, float)

    ALL_TAGS = (
        "填空題 12.9.1", "練習題 12.9.1", "挑戰題 12.9.1",
        "填空題 12.9.2", "練習題 12.9.2", "挑戰題 12.9.2",
        "填空題 12.9.3", "練習題 12.9.3", "挑戰題 12.9.3",
        "填空題 12.9.4", "練習題 12.9.4", "挑戰題 12.9.4",
        "填空題 12.9.5", "練習題 12.9.5", "挑戰題 12.9.5",
        "填空題 12.9.6", "練習題 12.9.6", "挑戰題 12.9.6",
    )

    def _has_real_bisect(calls, allowed_names, min_len=1):
        return any(nm in allowed_names and ln >= min_len for nm, ln, _, _ in calls)

    def _chk_1291_fill(g):
        c = _find_work_cell("填空題 12.9.1", lambda x: "insert_pos" in x["top_names"] and "prms129" in x["top_names"])
        if c is None:
            return (False, "請完成 12-9-1 填空題（引入 bisect 並呼叫查詢）！")
        for ovr, exp in (
            (None, 11),
            ({"prms129": [10, 20, 30, 40]}, 3),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, spy_bisect=True)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if not _has_real_bisect(r["bisect_calls"], ("bisect", "bisect_right", "bisect_left"), min_len=2):
                return (False, "請實際對目標串列呼叫 bisect 模組函式（勿用空串列死碼）！")
            v = r["env"].get("insert_pos")
            if not _is_int(v) or v != exp:
                return (False, f"預期 insert_pos={exp}！")
        return (True, "import bisect 與插入位置查詢兩組測資全過！")

    def _chk_1291_prac(g):
        c = _find_work_cell("練習題 12.9.1", lambda x: "raw_dt129" in x["top_names"] and "tg129" in x["top_names"])
        if c is None:
            return (False, "請完成 12-9-1 練習題（先排序再呼叫 bisect）！")
        for ovr, esrt, epos in (
            (None, [10, 20, 30, 40, 50], 2),
            ({"raw_dt129": [99, 1], "tg129": 50}, [1, 99], 1),
            ({"raw_dt129": [30, 10, 20, 20], "tg129": 20}, [10, 20, 20, 30], 3),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, spy_bisect=True)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if not _has_real_bisect(r["bisect_calls"], ("bisect", "bisect_right"), min_len=2):
                return (False, "請呼叫 bisect.bisect / bisect_right 查詢插入點！")
            lines = r["trimmed"].split("\n")
            if len(lines) < 2:
                return (False, "請分兩行依序印出排序後串列與插入位置索引！")
            if str(esrt) not in lines[0] or _int_tokens(lines[1]) != [epos]:
                return (False, f"預期第 1 行含排序 {esrt}、第 2 行僅印出插入位置 {epos}！")
        return (True, "排序後呼叫 bisect 三組測資全過！")

    def _chk_1291_chal(g):
        c = _find_work_cell("挑戰題 12.9.1", lambda x: "readings" in x["top_names"])
        if c is None:
            return (False, "請完成 12-9-1 挑戰題（0.0 與 100.0 邊界位置驗證）！")
        for ovr, esrt, emax in (
            (None, [3.8, 12.5, 19.0, 28.4, 45.2], 5),
            ({"readings": [50.0, 10.0, 30.0]}, [10.0, 30.0, 50.0], 3),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, spy_bisect=True)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            calls = [x for x in r["bisect_calls"] if x[0] in ("bisect", "bisect_right") and x[1] >= 2]
            queried = {float(x[2]) for x in calls if type(x[2]) in (int, float)}
            if 0.0 not in queried or 100.0 not in queried:
                return (False, "請對排序後的 readings 分別呼叫 bisect 查詢 0.0 與 100.0！")
            lines = r["trimmed"].split("\n")
            if len(lines) < 3:
                return (False, "請分三行印出排序後讀數、0.0 插入位置、100.0 插入位置！")
            if str(esrt) not in lines[0]:
                return (False, f"第 1 行應含排序後讀數 {esrt}！")
            ln1_toks = _int_tokens(lines[1])
            ln2_toks = _int_tokens(lines[2])
            if 0 not in ln1_toks or emax in ln1_toks:
                return (False, "第 2 行應印出 0.0 插入位置 0！")
            if emax not in ln2_toks:
                return (False, f"第 3 行應印出 100.0 插入位置 {emax}！")
        return (True, "兩端極值邊界 bisect 驗證兩組測資全過！")

    def _chk_1292_fill(g):
        c = _find_work_cell("填空題 12.9.2", lambda x: "mmbr129" in x["top_names"] and "query_id" in x["top_names"])
        if c is None:
            return (False, "請完成 12-9-2 填空題（bisect_left 與相等驗證）！")
        for ovr, eidx, efound in (
            (None, 2, True),
            ({"mmbr129": [101, 205, 308, 308, 412], "query_id": 308}, 2, True),
            ({"mmbr129": [101, 205, 308, 412, 550], "query_id": 300}, 2, False),
            ({"mmbr129": [101, 205, 308, 412, 550], "query_id": 999}, 5, False),
            ({"mmbr129": [101, 205, 308, 412, 550], "query_id": 1}, 0, False),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, spy_bisect=True)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if not _has_real_bisect(r["bisect_calls"], ("bisect_left",), min_len=2):
                return (False, "請實際呼叫 bisect_left 取得下界索引！")
            if r["env"].get("idx129") != eidx or r["env"].get("is_found") is not efound:
                return (False, f"預期 idx129={eidx}, is_found={efound}！")
        return (True, "bisect_left 下界查詢與相等驗證五組測資全過！")

    def _chk_1292_prac(g):
        c = _find_work_cell("練習題 12.9.2", lambda x: "grds129" in x["top_names"])
        if c is None:
            return (False, "請完成 12-9-2 練習題（bisect_left 秒算及格線）！")
        for ovr, exp in (
            (None, 1),
            ({"grds129": [60, 70, 80]}, 0),
            ({"grds129": [10, 20, 59]}, 3),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, spy_bisect=True)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if not _has_real_bisect(r["bisect_calls"], ("bisect_left",), min_len=2):
                return (False, "請實際呼叫 bisect_left 查詢及格線 60！")
            lines = r["trimmed"].split("\n")
            if len(lines) < 2 or _int_tokens(lines[0]) != [exp] or _int_tokens(lines[1]) != [exp]:
                return (False, f"預期第一個及格索引與不及格人數皆為 {exp}！")
        return (True, "bisect_left 及格線統計三組測資全過！")

    def _chk_1292_chal(g):
        c = _find_work_cell("挑戰題 12.9.2", lambda x: "get_fare" in x["top_names"])
        if c is None:
            return (False, "請完成 12-9-2 挑戰題（get_fare 函式）！")
        r = _run_cell_sandbox(c["tree"], spy_bisect=True)
        fn = r["env"].get("get_fare") if r["ok"] else None
        if not callable(fn):
            return (False, "找不到可呼叫的 get_fare 函式！")
        for dist, exp in ((28, 35), (70, 60), (15, 15), (10, 15), (60, 60), (45, 45)):
            ok, ret, _, _, bcalls = _call_fn_safe(fn, dist, spy_bisect=True)
            if not ok or not _is_int(ret) or ret != exp:
                return (False, f"get_fare({dist}) 預期 {exp}，實際 {ret!r}！")
            if not _has_real_bisect(bcalls, ("bisect_left",), min_len=2):
                return (False, "get_fare 內請實際呼叫 bisect_left！")
        return (True, "get_fare 六組門檻邊界與 bisect_left 驗證全過！")

    def _chk_1293_fill(g):
        c = _find_work_cell("填空題 12.9.3", lambda x: "sc129" in x["top_names"] and "tg18" in x["top_names"])
        if c is None:
            return (False, "請完成 12-9-3 填空題（bisect_right 與 ub129 - 1）！")
        for ovr, exp in (
            (None, 4),
            ({"sc129": [10, 50, 50, 90], "tg18": 50}, 2),
            ({"sc129": [50, 50, 50], "tg18": 50}, 2),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, spy_bisect=True)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if not _has_real_bisect(r["bisect_calls"], ("bisect_right", "bisect"), min_len=2):
                return (False, "請實際呼叫 bisect_right（或 bisect）！")
            v = r["env"].get("lst_pos")
            if not _is_int(v) or v != exp:
                return (False, f"預期最後出現索引 lst_pos={exp}！")
        return (True, "bisect_right 定位最後出現位置三組測資全過！")

    def _chk_1293_prac(g):
        c = _find_work_cell("練習題 12.9.3", lambda x: "arr129" in x["top_names"])
        if c is None:
            return (False, "請完成 12-9-3 練習題（bisect_right 上界與子串列）！")
        for ovr, eub, esub in (
            (None, 5, [5, 10, 15, 15, 15]),
            ({"arr129": [1, 2, 3]}, 3, [1, 2, 3]),
            ({"arr129": [20, 30]}, 0, []),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, spy_bisect=True)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if not _has_real_bisect(r["bisect_calls"], ("bisect_right", "bisect"), min_len=2):
                return (False, "請實際呼叫 bisect_right（或 bisect）！")
            lines = r["trimmed"].split("\n")
            if len(lines) < 3:
                return (False, "請分三行印出上界索引、<= 15 元素個數、符合子串列！")
            t0, t1 = _int_tokens(lines[0]), _int_tokens(lines[1])
            if not t0 or t0[-1] != eub or not t1 or t1[-1] != eub or str(esub) not in lines[2]:
                return (False, f"預期上界 {eub}、個數 {eub} 與子串列 {esub}！")
        return (True, "bisect_right 上界統計三組測資全過！")

    def _chk_1293_chal(g):
        c = _find_work_cell("挑戰題 12.9.3", lambda x: "exp_rcrd" in x["top_names"] and "tg19" in x["top_names"])
        if c is None:
            return (False, "請完成 12-9-3 挑戰題（雙界定位 [start, end] 區間）！")
        for ovr, es, ee in (
            (None, 4, 6),
            ({"exp_rcrd": [10, 50, 50, 80], "tg19": 50}, 1, 2),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, spy_bisect=True)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if not (
                _has_real_bisect(r["bisect_calls"], ("bisect_left",), min_len=2)
                and _has_real_bisect(r["bisect_calls"], ("bisect_right", "bisect"), min_len=2)
            ):
                return (False, "請同時呼叫 bisect_left 與 bisect_right（或 bisect）！")
            if f"[{es}, {ee}]" not in r["trimmed"]:
                return (False, f"預期區間 [{es}, {ee}]！")
        return (True, "雙界定位 [start, end] 區間兩組測資全過！")

    def _chk_1294_fill(g):
        c = _find_work_cell("填空題 12.9.4", lambda x: "ns129" in x["top_names"] and "cnt129" in x["top_names"])
        if c is None:
            return (False, "請完成 12-9-4 填空題（bisect_right - bisect_left）！")
        for ovr, exp in (
            (None, 4),
            ({"ns129": [20, 20, 30, 40, 40, 50]}, 5),
            ({"ns129": [1, 2, 100]}, 0),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, spy_bisect=True)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if not (
                _has_real_bisect(r["bisect_calls"], ("bisect_left",), min_len=2)
                and _has_real_bisect(r["bisect_calls"], ("bisect_right", "bisect"), min_len=2)
            ):
                return (False, "請同時呼叫 bisect_left 與 bisect_right（或 bisect）！")
            v = r["env"].get("cnt129")
            if not _is_int(v) or v != exp:
                return (False, f"預期 cnt129={exp}！")
        return (True, "雙界相減區間計數三組測資全過！")

    def _chk_1294_prac(g):
        c = _find_work_cell("練習題 12.9.4", lambda x: "hght129" in x["top_names"] and "qrs" in x["top_names"])
        if c is None:
            return (False, "請完成 12-9-4 練習題（批次多組區間人數查詢）！")
        for ovr, exp in (
            (None, [3, 1, 0]),
            ({"hght129": [100, 200], "qrs": [(50, 150), (100, 200)]}, [1, 2]),
            ({"hght129": [10, 10, 20, 20, 30], "qrs": [(10, 20), (25, 29)]}, [4, 0]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, spy_bisect=True)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if not (
                _has_real_bisect(r["bisect_calls"], ("bisect_left",), min_len=2)
                and _has_real_bisect(r["bisect_calls"], ("bisect_right", "bisect"), min_len=2)
            ):
                return (False, "請同時呼叫 bisect_left 與 bisect_right（或 bisect）！")
            if str(exp) not in r["trimmed"]:
                return (False, f"預期各區間人數清單 {exp}！")
        return (True, "批次多組區間人數查詢三組測資全過！")

    def _chk_1294_chal(g):
        c = _find_work_cell("挑戰題 12.9.4", lambda x: "orders" in x["top_names"])
        if c is None:
            return (False, "請完成 12-9-4 挑戰題（折價券訂單筆數與切片總金額）！")
        for ovr, ecnt, esum in (
            (None, 5, 5590),
            ({"orders": [100, 500, 500, 1500, 2000]}, 3, 2500),
            ({"orders": [100, 200, 3000]}, 0, 0),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, spy_bisect=True)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            has_l500 = any(nm == "bisect_left" and ln >= 2 and x == 500 for nm, ln, x, _ in r["bisect_calls"])
            has_r1500 = any(nm in ("bisect_right", "bisect") and ln >= 2 and x == 1500 for nm, ln, x, _ in r["bisect_calls"])
            if not (has_l500 and has_r1500):
                return (False, "請以 bisect_left(orders, 500) 與 bisect_right(orders, 1500) 查詢區間！")
            lines = r["trimmed"].split("\n")
            if len(lines) < 2 or _int_tokens(lines[0]) != [ecnt] or _int_tokens(lines[1]) != [esum]:
                return (False, f"預期第 1 行筆數 {ecnt}、第 2 行總金額 {esum}！")
        return (True, "折價券訂單筆數與切片總金額三組測資全過！")

    def _chk_1295_fill(g):
        c = _find_work_cell("填空題 12.9.5", lambda x: "tax_brkt" in x["top_names"] and "income" in x["top_names"])
        if c is None:
            return (False, "請完成 12-9-5 填空題（所得稅率級距查表）！")
        for ovr, eidx in (
            (None, 1),
            ({"income": 30}, 0),
            ({"income": 150}, 2),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, spy_bisect=True)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if not _has_real_bisect(r["bisect_calls"], ("bisect", "bisect_right", "bisect_left"), min_len=2):
                return (False, "請實際呼叫 bisect 查表取得稅率級距！")
            v = r["env"].get("brck_idx")
            if not _is_int(v) or v != eidx:
                return (False, f"預期級距索引 brck_idx={eidx}！")
        return (True, "所得稅率級距查表三組測資全過！")

    def _chk_1295_prac(g):
        c = _find_work_cell("練習題 12.9.5", lambda x: "get_rank" in x["top_names"])
        if c is None:
            return (False, "請完成 12-9-5 練習題（get_rank 函式）！")
        r = _run_cell_sandbox(c["tree"], spy_bisect=True)
        fn = r["env"].get("get_rank") if r["ok"] else None
        if not callable(fn):
            return (False, "找不到可呼叫的 get_rank 函式！")
        for pts, exp in (
            (800, "青銅"),
            (1000, "白銀"),
            (2000, "黃金"),
            (2500, "黃金"),
            (3000, "鑽石"),
            (3500, "鑽石"),
        ):
            ok, ret, _, _, bcalls = _call_fn_safe(fn, pts, spy_bisect=True)
            if not ok or ret != exp:
                return (False, f"get_rank({pts}) 預期 {exp!r}，實際 {ret!r}！")
            if not _has_real_bisect(bcalls, ("bisect_right", "bisect"), min_len=2):
                return (False, "get_rank 內請實際呼叫 bisect_right（或 bisect）！")
        return (True, "get_rank 六組段位邊界查表全過！")

    def _chk_1295_chal(g):
        c = _find_work_cell("挑戰題 12.9.5", lambda x: "calc_final_bill" in x["top_names"])
        if c is None:
            return (False, "請完成 12-9-5 挑戰題（calc_final_bill 函式）！")
        r = _run_cell_sandbox(c["tree"], spy_bisect=True)
        fn = r["env"].get("calc_final_bill") if r["ok"] else None
        if not callable(fn):
            return (False, "找不到可呼叫的 calc_final_bill 函式！")
        for amt, exp in (
            (500, 500),
            (1000, 900),
            (2500, 2250),
            (3000, 2400),
            (5000, 3500),
            (6000, 4200),
        ):
            ok, ret, _, _, bcalls = _call_fn_safe(fn, amt, spy_bisect=True)
            if not ok or type(ret) not in (int, float) or abs(ret - exp) > 1e-6:
                return (False, f"calc_final_bill({amt}) 預期 {exp}，實際 {ret!r}！")
            if not _has_real_bisect(bcalls, ("bisect_right", "bisect"), min_len=2):
                return (False, "calc_final_bill 內請實際呼叫 bisect_right（或 bisect）！")
        return (True, "calc_final_bill 六組滿額折扣邊界查表全過！")

    def _chk_1296_fill(g):
        c = _find_work_cell("填空題 12.9.6", lambda x: "live_temps" in x["top_names"] and "new_rdng" in x["top_names"])
        if c is None:
            return (False, "請完成 12-9-6 填空題（bisect.insort 動態插入）！")
        for ovr, exp in (
            (None, [18.5, 20.2, 21.4, 22.0, 25.5]),
            ({"live_temps": [10.0, 20.0], "new_rdng": 5.0}, [5.0, 10.0, 20.0]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, spy_bisect=True)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if not _has_real_bisect(r["bisect_calls"], ("insort", "insort_right", "insort_left"), min_len=1):
                return (False, "請實際呼叫 bisect.insort（勿用 append + sort 混充）！")
            if r["env"].get("live_temps") != exp:
                return (False, f"預期 live_temps={exp}！")
        return (True, "bisect.insort 動態有序插入兩組測資全過！")

    def _chk_1296_prac(g):
        c = _find_work_cell("練習題 12.9.6", lambda x: "tasks" in x["top_names"] and "new_tasks" in x["top_names"])
        if c is None:
            return (False, "請完成 12-9-6 練習題（動態維護緊急度任務清單）！")
        for ovr, exp in (
            (None, [1, 2, 3, 4, 5, 7, 8]),
            ({"tasks": [10], "new_tasks": [5]}, [5, 10]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, spy_bisect=True)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if not _has_real_bisect(r["bisect_calls"], ("insort", "insort_right", "insort_left"), min_len=1):
                return (False, "請實際呼叫 bisect.insort 插入任務！")
            if r["env"].get("tasks") != exp or str(exp) not in r["trimmed"]:
                return (False, f"預期最終任務清單 {exp}！")
        return (True, "bisect.insort 任務清單維護兩組測資全過！")

    def _chk_1296_chal(g):
        c = _find_work_cell("挑戰題 12.9.6", lambda x: "strm" in x["top_names"] and "incoming" in x["top_names"])
        if c is None:
            return (False, "請完成 12-9-6 挑戰題（動態串流數據中位數監控）！")
        for ovr, exp_steps, exp_meds in (
            (None, [[40], [10, 40], [10, 30, 40], [10, 30, 40, 50], [10, 20, 30, 40, 50]], [40, 40, 30, 40, 30]),
            ({"strm": [], "incoming": [50, 10, 30]}, [[50], [10, 50], [10, 30, 50]], [50, 50, 30]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, spy_bisect=True)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            ins_calls = [x for x in r["bisect_calls"] if x[0] in ("insort", "insort_right", "insort_left")]
            if len(ins_calls) < len(exp_meds):
                return (False, "每讀入一筆串流數據皆須呼叫 bisect.insort 插入！")
            exp_final = exp_steps[-1]
            if r["env"].get("strm") != exp_final:
                return (False, f"預期最終 strm={exp_final}！")
            step_lines = [ln for ln in r["trimmed"].split("\n") if "[" in ln]
            if len(step_lines) < len(exp_meds):
                return (False, "請在每讀入一筆數字後印出當前數列與中位數！")
            for sln, st_arr, smed in zip(step_lines[-len(exp_meds):], exp_steps, exp_meds):
                if str(st_arr) not in sln:
                    return (False, f"串流過程應印出當前有序數列 {st_arr}！")
                tail_toks = _int_tokens(sln)
                if not tail_toks or tail_toks[-1] != smed:
                    return (False, f"串流步驟 {st_arr} 的中位數應印出 {smed}！")
        return (True, "動態中位數監控器兩組測資全過！")

    test_cases = [
        ("12-9-1", "範例題", "執行範例：引入 bisect 模組與基本定位查詢", 5, ("demo_p129",),
         lambda g: _check_demo(lambda c: "demo_p129" in c["top_names"], {"demo_p129": lambda v: _is_int(v) and v == 2})),
        ("12-9-1", "填空題", "import bisect 引入與插入位置查詢", 5, ("insert_pos",), _chk_1291_fill),
        ("12-9-1", "練習題", "先排序後呼叫 bisect 找出目標插入點", 5, ("raw_dt129", "tg129"), _chk_1291_prac),
        ("12-9-1", "挑戰題", "極小極大兩極端值在 0 與 len 之邊界表現", 5, ("readings",), _chk_1291_chal),

        ("12-9-2", "範例題", "執行範例：bisect_left 實戰演練", 4, ("demo_idx30", "demo_idx25"),
         lambda g: _check_demo(lambda c: "demo_idx30" in c["top_names"], {
             "demo_idx30": lambda v: v == 2,
             "demo_idx25": lambda v: v == 2,
         })),
        ("12-9-2", "填空題", "bisect_left 下界查詢與相等驗證", 4, ("is_found", "idx129"), _chk_1292_fill),
        ("12-9-2", "練習題", "及格線門檻索引與不及格人數秒算", 4, ("grds129",), _chk_1292_prac),
        ("12-9-2", "挑戰題", "里程計費門檻查表與封頂設計", 4, ("zones",), _chk_1292_chal),

        ("12-9-3", "範例題", "執行範例：bisect_left 與 bisect_right 對照", 4, ("demo_ilft", "demo_irght"),
         lambda g: _check_demo(lambda c: "demo_irght" in c["top_names"], {
             "demo_ilft": lambda v: v == 1,
             "demo_irght": lambda v: v == 4,
         })),
        ("12-9-3", "填空題", "bisect_right 上界查詢與最後出現位置 ub - 1", 4, ("lst_pos",), _chk_1293_fill),
        ("12-9-3", "練習題", "上界索引與小於等於目標之元素統計", 4, ("arr129",), _chk_1293_prac),
        ("12-9-3", "挑戰題", "雙界結合一次定位重複元素之 [start, end] 區間", 4, ("exp_rcrd", "tg19"), _chk_1293_chal),

        ("12-9-4", "範例題", "執行範例：雙界相減計數神技演示", 4, ("demo_cnt60", "demo_c789"),
         lambda g: _check_demo(lambda c: "demo_c789" in c["top_names"], {
             "demo_cnt60": lambda v: v == 3,
             "demo_c789": lambda v: v == 4,
         })),
        ("12-9-4", "填空題", "雙界相減 r129 - l129 秒算區間元素總數", 4, ("cnt129",), _chk_1294_fill),
        ("12-9-4", "練習題", "批次多組區間範圍人數極速查詢", 4, ("hght129", "qrs"), _chk_1294_prac),
        ("12-9-4", "挑戰題", "折價券資格訂單筆數與切片總金額計算", 4, ("orders",), _chk_1294_chal),

        ("12-9-5", "範例題", "執行範例：bisect 實現極速等第查表神器", 4, ("demo_brkp",),
         lambda g: _check_demo(lambda c: "demo_score_to_grade" in c["top_names"], {}, ["35 分 -> 評定等第: F", "100 分 -> 評定等第: A"])),
        ("12-9-5", "填空題", "所得稅率級距查表免寫多重分支", 4, ("brck_idx",), _chk_1295_fill),
        ("12-9-5", "練習題", "遊戲積分段位名稱極速查表", 4, ("get_rank",), _chk_1295_prac),
        ("12-9-5", "挑戰題", "購物消費滿額階梯折扣查表實付金額", 4, ("calc_final_bill",), _chk_1295_chal),

        ("12-9-6", "範例題", "執行範例：bisect.insort() 動態維護有序序列", 4, ("demo_b129",),
         lambda g: _check_demo(lambda c: "demo_b129" in c["top_names"], {
             "demo_b129": lambda v: v == [100, 100, 250, 350, 400, 500, 650, 800, 950],
         })),
        ("12-9-6", "填空題", "bisect.insort 動態有序插入新測量值", 4, ("live_temps",), _chk_1296_fill),
        ("12-9-6", "練習題", "維護即時緊急度待辦任務有序清單", 4, ("tasks",), _chk_1296_prac),
        ("12-9-6", "挑戰題", "動態串流數據中位數 (Running Median) 監控", 4, ("strm",), _chk_1296_chal),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 bisect 模組與區間查表，第 12 章完美收官！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，bisect_left / right 與 insort 應用清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 12-9：內建二分搜尋模組：bisect 與數值區間查詢應用 —— 自動評分報告")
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
        "unit": "12-9",
        "unit_title": "內建二分搜尋模組：bisect 與數值區間查詢應用",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_12_9.py",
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
auto_grade_unit_12_9()

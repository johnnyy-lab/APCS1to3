# ==============================================================================
# 🧪 《PythAPCS123》單元 12-7：二分搜尋法手刻演算法一：猜數字模型與精確匹配 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_12_7.py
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
NOTEBOOK_FILE = "PythAPCS123_12-7_binary_search_exact_match.ipynb"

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


def auto_grade_unit_12_7(env=None):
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
        "填空題 12.7.1", "練習題 12.7.1", "挑戰題 12.7.1",
        "填空題 12.7.2", "練習題 12.7.2", "挑戰題 12.7.2",
        "填空題 12.7.3", "練習題 12.7.3", "挑戰題 12.7.3",
        "填空題 12.7.4", "練習題 12.7.4", "挑戰題 12.7.4",
        "填空題 12.7.5", "練習題 12.7.5", "挑戰題 12.7.5",
        "填空題 12.7.6", "練習題 12.7.6", "挑戰題 12.7.6",
    )

    def _find_prev_fn(own_tag, fn_name):
        c = _latest_cell(
            cells,
            lambda x: not _is_demo_cell(x)
            and own_tag not in _comment_lines(x["src"])
            and fn_name in x["top_names"],
        )
        return c

    def _chk_1271_fill(g):
        c = _find_work_cell("填空題 12.7.1", lambda x: "usr_inpt" in x["top_names"])
        if c is None:
            return (False, "請完成 12-7-1 填空題（呼叫 usr_inpt.sort()）！")
        if not _has_live_method_call(c["tree"], "usr_inpt", "sort"):
            return (False, "請使用 usr_inpt.sort() 進行原地升序排序！")
        for ovr, exp in (
            (None, [12, 34, 60, 78, 95]),
            ({"usr_inpt": [5, 1, 9, 2]}, [1, 2, 5, 9]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if r["env"].get("usr_inpt") != exp:
                return (False, f"預期排序後 usr_inpt={exp}！")
        return (True, "原地升序排序滿足二分前提驗證通過！")

    def _chk_1271_prac(g):
        c = _find_work_cell("練習題 12.7.1", lambda x: "ns_chck" in x["top_names"])
        if c is None:
            return (False, "請完成 12-7-1 練習題（檢驗單調性與自動排序修復）！")
        for ovr, exp_lst, need_fix in (
            (None, [1, 2, 5, 8], True),
            ({"ns_chck": [10, 20, 30]}, [10, 20, 30], False),
            ({"ns_chck": [10, 10, 20]}, [10, 10, 20], False),
            ({"ns_chck": [9, 7, 5]}, [5, 7, 9], True),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            out = r["trimmed"]
            if str(exp_lst) not in out:
                return (False, f"最終串列應為 {exp_lst}！")
            if need_fix:
                if "未排序" not in out or "已排序" in out:
                    return (False, "未排序串列應輸出自動排序修復訊息！")
            else:
                if "已排序" not in out or "未排序" in out:
                    return (False, "已排序（非遞減）串列應輸出「已排序，可安全二分搜尋」！")
        return (True, "單調性檢驗與自動修復四組測資全過！")

    def _chk_1271_chal(g):
        c = _find_work_cell("挑戰題 12.7.1", lambda x: "wrds127" in x["top_names"])
        if c is None:
            return (False, "請完成 12-7-1 挑戰題（單字排序並定位正中間單字）！")
        for ovr, exp_lst, exp_mid in (
            (None, ["apple", "banana", "grape", "orange", "watermelon"], "grape"),
            ({"wrds127": ["z", "a", "m"]}, ["a", "m", "z"], "m"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if r["env"].get("wrds127") != exp_lst or exp_mid not in r["trimmed"]:
                return (False, f"預期排序 {exp_lst} 與正中間單字 '{exp_mid}'！")
        return (True, "單字字典序排序與中間定位兩組測資全過！")

    def _chk_1272_fill(g):
        c = _find_work_cell("填空題 12.7.2", lambda x: "lft" in x["top_names"] and "rght" in x["top_names"])
        if c is None:
            return (False, "請完成 12-7-2 填空題（lft = 0, rght = len(srt_ns) - 1）！")
        for ovr, exp_r in (
            (None, 5),
            ({"srt_ns": [1, 2, 3, 4, 5, 6, 7, 8, 9]}, 8),
            ({"srt_ns": [42]}, 0),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            lv, rv = r["env"].get("lft"), r["env"].get("rght")
            if not (_is_int(lv) and lv == 0 and _is_int(rv) and rv == exp_r):
                return (False, f"預期 lft=0, rght={exp_r}（請用 len(srt_ns) - 1，勿寫死）！")
        return (True, "雙指標初始邊界三組測資全過！")

    def _chk_1272_prac(g):
        c = _find_work_cell("練習題 12.7.2", lambda x: "srt_dt127" in x["top_names"] and "tg127" in x["top_names"])
        if c is None:
            return (False, "請完成 12-7-2 練習題（模擬首回合區間與指針更新方向）！")
        for ovr, exp_rng, exp_mid_val, exp_mid_idx, exp_dir, exp_idx in (
            (None, "[0, 6]", 40, 3, "right", 2),
            ({"srt_dt127": [2, 4, 6, 8, 10], "tg127": 9}, "[0, 4]", 6, 2, "left", 3),
            ({"srt_dt127": [10, 20, 30], "tg127": 20}, "[0, 2]", 20, 1, "hit", 1),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            lines = r["trimmed"].split("\n")
            if len(lines) < 3:
                return (False, "請輸出三行：初回區間、中間值（含索引）、下一步更新方向！")
            if exp_rng not in lines[0]:
                return (False, f"第 1 行應印出初回區間 {exp_rng}！")
            mid_toks = _int_tokens(lines[1])
            if exp_mid_val not in mid_toks or exp_mid_idx not in mid_toks:
                return (False, f"第 2 行應印出中間值 {exp_mid_val} 與索引 {exp_mid_idx}！")
            ln3 = lines[2]
            if exp_dir == "right":
                if "right" not in ln3 or "left" in ln3 or "命中" in ln3 or _int_tokens(ln3) != [exp_idx]:
                    return (False, f"第 3 行應提示更新 right = {exp_idx}！")
            elif exp_dir == "left":
                if "left" not in ln3 or "right" in ln3 or "命中" in ln3 or _int_tokens(ln3) != [exp_idx]:
                    return (False, f"第 3 行應提示更新 left = {exp_idx}！")
            else:
                if "命中" not in ln3 or "left" in ln3 or "right" in ln3:
                    return (False, "初回直接命中時第 3 行應印出命中訊息！")
        return (True, "首回合區間與更新方向三組測資全過！")

    def _chk_1272_chal(g):
        c = _find_work_cell("挑戰題 12.7.2", lambda x: "ns127" in x["top_names"] and "tg13" in x["top_names"])
        if c is None:
            return (False, "請完成 12-7-2 挑戰題（while 追蹤無解收斂總回合數）！")
        if not _has_bsearch_structure(c["tree"]) or _uses_forbidden_shortcut(c["tree"]):
            return (False, "請手刻 while 二分搜尋與 // 2（禁偷用 bisect / index / in）！")
        lt = _prune_dead_tree(c["tree"], keep_defs=True)
        has_upd = any(
            isinstance(n, ast.While)
            and any(isinstance(sub, (ast.Assign, ast.AugAssign)) and any(isinstance(op, (ast.Add, ast.Sub)) for op in ast.walk(sub) if isinstance(op, (ast.Add, ast.Sub))) for sub in ast.walk(n))
            for n in ast.walk(lt)
        )
        if not has_upd:
            return (False, "while 迴圈內須實際更新搜尋邊界與計數！")
        for ovr, tg_val, exp_steps in (
            (None, 75, 4),
            ({"ns127": [1, 2, 3, 4, 5, 6, 7], "tg13": 99}, 99, 3),
            ({"ns127": [10, 20, 30, 40, 50], "tg13": 30}, 30, 1),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, max_steps=2000)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或疑似無窮迴圈（請檢查 l = mid + 1 / r = mid - 1）！")
            toks = [t for t in _int_tokens(r["trimmed"]) if t != tg_val]
            if toks != [exp_steps]:
                return (False, f"預期回合數為 {exp_steps}（不可夾帶多餘回合數字）！")
        return (True, "無解收斂回合追蹤三組測資全過！")

    def _chk_1273_fill(g):
        c = _find_work_cell("填空題 12.7.3", lambda x: "mid_index" in x["top_names"])
        if c is None:
            return (False, "請完成 12-7-3 填空題（(crrn_lft + crrn_rght) // 2）！")
        for ovr, exp in (
            (None, 8),
            ({"crrn_lft": 0, "crrn_rght": 10}, 5),
            ({"crrn_lft": 7, "crrn_rght": 14}, 10),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            v = r["env"].get("mid_index")
            if not _is_int(v) or v != exp:
                return (False, f"預期 mid_index={exp}（請務必加小括號再整除 2）！")
        return (True, "中間索引整數除法三組測資全過！")

    def _chk_1273_prac(g):
        c = _find_work_cell("練習題 12.7.3", lambda x: "bounds" in x["top_names"])
        if c is None:
            return (False, "請完成 12-7-3 練習題（列表生成式計算各組 mid）！")
        if not _has_live_node(c["tree"], ast.ListComp):
            return (False, "請使用列表生成式計算中間索引清單！")
        for ovr, exp in (
            (None, [5, 5, 5, 8]),
            ({"bounds": [(1, 2), (2, 3)]}, [1, 2]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if str(exp) not in r["trimmed"]:
                return (False, f"預期中間索引清單 {exp}！")
        return (True, "批次計算中間索引兩組測資全過！")

    def _chk_1273_chal(g):
        c = _find_work_cell("挑戰題 12.7.3", lambda x: "N127" in x["top_names"])
        if c is None:
            return (False, "請完成 12-7-3 挑戰題（計算 mid3 左右兩側長度）！")
        for ovr, nval, em, el, er in (
            (None, 9, 4, 4, 4),
            ({"N127": 10}, 10, 4, 4, 5),
            ({"N127": 1}, 1, 0, 0, 0),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            lines = r["trimmed"].split("\n")
            if len(lines) < 2:
                return (False, "請輸出兩行：總長度與 mid3、左半與右半區間長度！")
            ln1_toks = [t for t in _int_tokens(lines[0]) if t != nval]
            if ln1_toks != [em]:
                return (False, f"第 1 行應印出 mid3={em}！")
            if _int_tokens(lines[1]) != [el, er]:
                return (False, f"第 2 行應依序印出左長={el}、右長={er}！")
        return (True, "左右區間長度驗證三組測資全過！")

    def _chk_1274_fill(g):
        c = _find_work_cell("填空題 12.7.4", lambda x: "arr127" in x["top_names"] and "tg14" in x["top_names"])
        if c is None:
            return (False, "請完成 12-7-4 填空題（while <= 與 mid + 1 / mid - 1）！")
        if not _has_bsearch_structure(c["tree"]) or _uses_forbidden_shortcut(c["tree"]):
            return (False, "請手刻 while 二分搜尋與 // 2（禁偷用 bisect / index / in）！")
        for ovr, el, er, hit in (
            (None, 4, 3, False),
            ({"arr127": [10, 20, 30, 40, 50], "tg14": 10}, None, None, True),
            ({"arr127": [10, 20, 30, 40, 50], "tg14": 50}, None, None, True),
            ({"arr127": [42], "tg14": 42}, None, None, True),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, max_steps=2000)
            if not r["ok"]:
                return (False, "執行異常或疑似無窮迴圈（請確認 mid + 1 / mid - 1）！")
            if hit:
                if not _is_clean_output(r) or "找到目標" not in r["trimmed"]:
                    return (False, "目標存在（含單元素）時應命中（請檢查 while lft127 <= rght127）！")
            else:
                if r["trimmed"] != "":
                    return (False, "目標不存在時不應印出「找到目標」！")
                if r["env"].get("lft127") != el or r["env"].get("rght127") != er:
                    return (False, f"無解退出時預期 lft127={el}, rght127={er}！")
        return (True, "閉區間三劍客四組邊界測資全過！")

    def _chk_1274_prac(g):
        c = _find_work_cell("練習題 12.7.4", lambda x: "prms" in x["top_names"] and "tg15" in x["top_names"])
        if c is None:
            return (False, "請完成 12-7-4 練習題（質數清單手刻二分搜尋）！")
        if not _has_bsearch_structure(c["tree"]) or _uses_forbidden_shortcut(c["tree"]):
            return (False, "請手刻 while 二分搜尋與 // 2（禁偷用 bisect / index / in）！")
        big = list(range(0, 4000, 2))
        for ovr, exp_idx, step_lim in (
            (None, 5, 2000),
            ({"prms": [2, 3, 5, 7, 11, 13, 17, 19], "tg15": 9}, -1, 2000),
            ({"prms": [2, 3, 5, 7, 11, 13, 17, 19], "tg15": 2}, 0, 2000),
            ({"prms": [2, 3, 5, 7, 11, 13, 17, 19], "tg15": 19}, 7, 2000),
            ({"prms": big, "tg15": 3998}, 1999, 450),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, max_steps=step_lim)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常、死迴圈或非 O(log N) 步數超限（請勿改用線性掃描）！")
            out = r["trimmed"]
            if exp_idx == -1:
                if "不在質數清單中" not in out or "找到質數" in out:
                    return (False, "找不到時應印出「不在質數清單中」！")
            else:
                if "不在質數清單中" in out or _int_tokens(out) != [exp_idx]:
                    return (False, f"目標索引應為 {exp_idx}！")
        return (True, "質數清單二分搜尋（含 N=2000 步數驗證）全過！")

    def _chk_1274_chal(g):
        c = _find_work_cell("挑戰題 12.7.4", lambda x: "tst_arr" in x["top_names"] and "tg16" in x["top_names"])
        if c is None:
            return (False, "請完成 12-7-4 挑戰題（驗證退出時 left == right + 1）！")
        if not _has_bsearch_structure(c["tree"]) or _uses_forbidden_shortcut(c["tree"]):
            return (False, "請手刻 while 二分搜尋與 // 2（禁偷用 bisect / index / in）！")
        for ovr, el, er in (
            (None, 2, 1),
            ({"tst_arr": [10, 20, 30, 40], "tg16": 5}, 0, -1),
            ({"tst_arr": [10, 20, 30, 40], "tg16": 99}, 4, 3),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, max_steps=2000)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或疑似無窮迴圈！")
            lines = r["trimmed"].split("\n")
            if len(lines) < 2:
                return (False, "請輸出兩行：最後 left/right 狀態與 left == right + 1 驗證結果！")
            if _int_tokens(lines[0]) != [el, er]:
                return (False, f"第 1 行應依序印出退出狀態 left={el}, right={er}！")
            if "True" not in lines[1] or "False" in lines[1]:
                return (False, "第 2 行應印出驗證結果 True！")
        return (True, "盾牌交叉錯位驗證三組測資全過！")

    def _chk_1275_fill(g):
        c = _find_work_cell("填空題 12.7.5", lambda x: "max_cmp" in x["top_names"])
        if c is None:
            return (False, "請完成 12-7-5 填空題（math.ceil(math.log2(data_scale))）！")
        if not _has_live_call(c["tree"], "log2"):
            return (False, "請呼叫 math.log2(data_scale) 計算對數上限！")
        for ovr, exp in (
            (None, 20),
            ({"data_scale": 1024}, 10),
            ({"data_scale": 1000}, 10),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            v = r["env"].get("max_cmp")
            if not _is_int(v) or v != exp:
                return (False, f"預期 max_cmp={exp}！")
        return (True, "百萬資料對數比對次數上限驗證通過！")

    def _chk_1275_prac(g):
        c = _find_work_cell("練習題 12.7.5", lambda x: "N49" in x["top_names"])
        if c is None:
            return (False, "請完成 12-7-5 練習題（線性與二分比對次數差額）！")
        for ovr, elin, ebin, esav in (
            (None, 1024, 10, 1014),
            ({"N49": 64}, 64, 6, 58),
            ({"N49": 1000}, 1000, 10, 990),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            lines = r["trimmed"].split("\n")
            if len(lines) < 3:
                return (False, "請分三行依序印出線性次數、二分次數、節省比對次數！")
            if _int_tokens(lines[0]) != [elin] or _int_tokens(lines[1]) != [ebin] or _int_tokens(lines[2]) != [esav]:
                return (False, f"預期三行依序為線性={elin}, 二分={ebin}, 差額={esav}！")
        return (True, "比對次數差額三組測資全過！")

    def _chk_1275_chal(g):
        c = _find_work_cell("挑戰題 12.7.5", lambda x: "N50" in x["top_names"])
        if c is None:
            return (False, "請完成 12-7-5 挑戰題（伺服器每秒可承受查詢上限）！")
        for ovr, ecmp, eqps in (
            (None, 24, 4166),
            ({"N50": 1024}, 10, 10000),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            lines = r["trimmed"].split("\n")
            if len(lines) >= 2:
                if _int_tokens(lines[0]) != [ecmp] or _int_tokens(lines[1]) != [eqps]:
                    return (False, f"預期每次 {ecmp} 次比對、每秒約 {eqps} 次查詢！")
            else:
                if _int_tokens(lines[0]) != [ecmp, eqps]:
                    return (False, f"預期每次 {ecmp} 次比對、每秒約 {eqps} 次查詢！")
        return (True, "伺服器查詢上限評估兩組測資全過！")

    def _verify_exact_bsearch_fn(fn, fn_node):
        if not callable(fn):
            return False, "找不到可呼叫的二分搜尋函式！"
        if not _has_bsearch_structure(fn_node) or _uses_forbidden_shortcut(fn_node):
            return False, "請手刻 while 二分搜尋與 // 2（禁偷用 bisect / index / in）！"
        big = list(range(0, 4000, 2))
        cases = [
            ([], 5, -1, 150),
            ([42], 42, 0, 150),
            ([42], 7, -1, 150),
            ([2, 4, 6, 8, 10], 2, 0, 150),
            ([2, 4, 6, 8, 10], 10, 4, 150),
            ([2, 4, 6, 8, 10], 8, 3, 150),
            ([2, 4, 6, 8, 10], 5, -1, 150),
            ([2, 4, 6, 8, 10], 1, -1, 150),
            ([2, 4, 6, 8, 10], 99, -1, 150),
            (big, 3998, 1999, 250),
            (big, 1, -1, 250),
        ]
        for arr, x, exp, lim in cases:
            ok, ret, _, steps, _ = _call_fn_safe(fn, arr, x, max_steps=lim)
            if not ok:
                return False, "執行異常、死迴圈或超過 O(log N) 步數上限！"
            if not _is_int(ret) or ret != exp:
                return False, f"搜尋 x={x} 預期回傳 {exp}，實際 {ret!r}！"
        return True, "ok"

    def _chk_1276_fill(g):
        c = _find_work_cell("填空題 12.7.6", lambda x: "my_bsearch" in x["top_names"])
        if c is None:
            return (False, "請完成 12-7-6 填空題（默寫 my_bsearch）！")
        r = _run_cell_sandbox(c["tree"])
        if not r["ok"]:
            return (False, "填空題執行異常！")
        ok, msg = _verify_exact_bsearch_fn(r["env"].get("my_bsearch"), _get_fn_def_node(c["tree"], "my_bsearch"))
        if not ok:
            return (False, msg)
        return (True, "my_bsearch 全套邊界與 N=2000 O(log N) 測試全過！")

    def _chk_1276_prac(g):
        c = _find_work_cell("練習題 12.7.6", lambda x: "member_ids" in x["top_names"] and "login_id" in x["top_names"])
        if c is None:
            return (False, "請完成 12-7-6 練習題（會員登入二分驗證）！")
        if _uses_forbidden_shortcut(c["tree"]):
            return (False, "禁止偷用 bisect / index / count / in（或 set）繞過手刻二分搜尋！")
        pre_env = None
        fn_node = _get_fn_def_node(c["tree"], "binary_search")
        if fn_node is None:
            pc = _find_prev_fn("練習題 12.7.6", "binary_search")
            if pc is None:
                return (False, "請在格內定義手刻 binary_search 函式！")
            pr = _run_cell_sandbox(pc["tree"])
            fn_node = _get_fn_def_node(pc["tree"], "binary_search")
            if pr["ok"] and callable(pr["env"].get("binary_search")):
                pre_env = {"binary_search": pr["env"]["binary_search"]}
        r0 = _run_cell_sandbox(c["tree"], pre_env=pre_env)
        if not r0["ok"]:
            return (False, "練習題執行異常！")
        ok_fn, msg_fn = _verify_exact_bsearch_fn(r0["env"].get("binary_search"), fn_node)
        if not ok_fn:
            return (False, msg_fn)
        big = list(range(0, 4000, 2))
        for ovr, exp_idx, lim in (
            (None, 2, 2000),
            ({"member_ids": [101, 204, 305, 408, 512], "login_id": 999}, -1, 2000),
            ({"member_ids": big, "login_id": 3998}, 1999, 450),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, pre_env=pre_env, max_steps=lim)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常、死迴圈或非 O(log N) 步數超限！")
            out = r["trimmed"]
            if exp_idx == -1:
                if "登入失敗" not in out or "登入成功" in out:
                    return (False, "無效帳號應印出「登入失敗，無效的帳號」！")
            else:
                if "登入失敗" in out or _int_tokens(out) != [exp_idx]:
                    return (False, f"有效帳號應印出會員序號 {exp_idx}！")
        return (True, "會員登入二分驗證（含 N=2000 步數驗證）全過！")

    def _chk_1276_chal(g):
        c = _find_work_cell("挑戰題 12.7.6", lambda x: "blck127" in x["top_names"] and "transfers" in x["top_names"])
        if c is None:
            return (False, "請完成 12-7-6 挑戰題（黑名單轉帳帳號二分攔截）！")
        if _uses_forbidden_shortcut(c["tree"]):
            return (False, "禁止偷用 bisect / index / count / in（或 set）繞過手刻二分搜尋！")
        # 主程式禁偷用 set() 繞過
        if _has_live_call(c["tree"], "set", keep_defs=False):
            return (False, "請使用手刻 binary_search 逐筆查詢黑名單（禁改用 set）！")
        pre_env = None
        fn_node = _get_fn_def_node(c["tree"], "binary_search")
        if fn_node is None:
            pc = _find_prev_fn("挑戰題 12.7.6", "binary_search")
            if pc is None:
                return (False, "請在格內定義手刻 binary_search 函式！")
            pr = _run_cell_sandbox(pc["tree"])
            fn_node = _get_fn_def_node(pc["tree"], "binary_search")
            if pr["ok"] and callable(pr["env"].get("binary_search")):
                pre_env = {"binary_search": pr["env"]["binary_search"]}
        r0 = _run_cell_sandbox(c["tree"], pre_env=pre_env)
        if not r0["ok"]:
            return (False, "挑戰題執行異常！")
        ok_fn, msg_fn = _verify_exact_bsearch_fn(r0["env"].get("binary_search"), fn_node)
        if not ok_fn:
            return (False, msg_fn)
        big = list(range(0, 4000, 2))
        for ovr, exp, forbidden in (
            (None, [10050, 10900], "[3998, 2]"),
            ({"blck127": big, "transfers": [1, 3998, 2, 5000]}, [3998, 2], "[10050, 10900]"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, pre_env=pre_env, max_steps=600 if ovr else 2000)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常、死迴圈或非 O(log N) 步數超限！")
            if str(exp) not in r["trimmed"] or forbidden in r["trimmed"]:
                return (False, f"預期攔截黑名單帳號清單 {exp}！")
        return (True, "黑名單二分攔截（含 N=2000 步數驗證）全過！")

    test_cases = [
        ("12-7-1", "範例題", "執行範例：未排序二分搜尋慘劇與先排序正道", 5, ("demo_srtns",),
         lambda g: _check_demo(lambda c: "demo_srtns" in c["top_names"], {"demo_srtns": lambda v: v == [10, 30, 50, 70, 90]})),
        ("12-7-1", "填空題", "原地升序排序滿足二分前提", 5, ("usr_inpt",), _chk_1271_fill),
        ("12-7-1", "練習題", "檢驗單調性與自動修復排序", 5, ("ns_chck",), _chk_1271_prac),
        ("12-7-1", "挑戰題", "單字字典序排序與正中間定位", 5, ("wrds127",), _chk_1271_chal),

        ("12-7-2", "範例題", "執行範例：觀察雙指標區間折半過程", 4, ("demo_rnum",),
         lambda g: _check_demo(lambda c: "demo_a127" in c["top_names"], {}, ["命中目標", "索引 5"])),
        ("12-7-2", "填空題", "雙指標初始邊界 lft 與 len - 1", 4, ("lft", "rght"), _chk_1272_fill),
        ("12-7-2", "練習題", "模擬首回合區間與指針更新方向", 4, ("srt_dt127",), _chk_1272_prac),
        ("12-7-2", "挑戰題", "追蹤無解收斂過程之總回合數", 4, ("ns127", "tg13"), _chk_1272_chal),

        ("12-7-3", "範例題", "執行範例：中間索引計算與奇偶長度驗證", 4, ("demo_mid1", "demo_mid2", "demo_wmid"),
         lambda g: _check_demo(lambda c: "demo_wmid" in c["top_names"], {
             "demo_mid1": lambda v: v == 2,
             "demo_mid2": lambda v: v == 2,
             "demo_wmid": lambda v: v == 2,
         })),
        ("12-7-3", "填空題", "整數除法計算中間索引 (l + r) // 2", 4, ("mid_index",), _chk_1273_fill),
        ("12-7-3", "練習題", "批次計算多組邊界之中間索引", 4, ("bounds",), _chk_1273_prac),
        ("12-7-3", "挑戰題", "驗證中間值左右兩側元素分佈規模", 4, ("N127",), _chk_1273_chal),

        ("12-7-4", "範例題", "執行範例：閉區間三劍客收斂展示", 4, ("demo_fone",),
         lambda g: _check_demo(lambda c: "demo_fone" in c["top_names"], {"demo_fone": lambda v: v is True})),
        ("12-7-4", "填空題", "閉區間 while 條件與 +1 / -1 跳躍", 4, ("lft127", "rght127"), _chk_1274_fill),
        ("12-7-4", "練習題", "質數清單二分搜尋實作", 4, ("prms", "tg15"), _chk_1274_prac),
        ("12-7-4", "挑戰題", "驗證退出瞬間 left == right + 1 交叉", 4, ("tst_arr", "tg16"), _chk_1274_chal),

        ("12-7-5", "範例題", "執行範例：二分搜尋對數級威力實測", 4, ("demo_c127",),
         lambda g: _check_demo(lambda c: "demo_c127" in c["top_names"], {"demo_c127": lambda v: _is_int(v) and v == 20})),
        ("12-7-5", "填空題", "以 math.log2 推算百萬資料比對次數", 4, ("max_cmp",), _chk_1275_fill),
        ("12-7-5", "練習題", "線性比對與對數比對之節省差額", 4, ("N49",), _chk_1275_prac),
        ("12-7-5", "挑戰題", "高負載伺服器二分搜尋查詢上限評估", 4, ("N50",), _chk_1275_chal),

        ("12-7-6", "範例題", "執行範例：手刻精確二分搜尋標準模板實戰", 4, ("demo_slbrr",),
         lambda g: _check_demo(lambda c: "demo_binary_search" in c["top_names"], {}, ["索引 3", "索引 8", "索引 0", "回傳 -1"])),
        ("12-7-6", "填空題", "默寫標準二分搜尋核心函數模板", 4, ("my_bsearch",), _chk_1276_fill),
        ("12-7-6", "練習題", "會員登入序號精確二分匹配", 4, ("member_ids", "login_id"), _chk_1276_prac),
        ("12-7-6", "挑戰題", "二分搜尋極速攔截黑名單交易帳號", 4, ("blck127", "transfers"), _chk_1276_chal),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通手刻精確二分搜尋與對數收斂，考場零死迴圈！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，閉區間折半與指針更新觀念清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 12-7：二分搜尋法手刻演算法一：猜數字模型與精確匹配 —— 自動評分報告")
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
        "unit": "12-7",
        "unit_title": "二分搜尋法手刻演算法一：猜數字模型與精確匹配",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_12_7.py",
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
auto_grade_unit_12_7()

# ==============================================================================
# 🧪 《PythAPCS123》單元 12-8：二分搜尋法手刻演算法二：邊界二分搜尋（Lower / Upper Bound） —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_12_8.py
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
NOTEBOOK_FILE = "PythAPCS123_12-8_binary_search_boundary_lower_upper_bound.ipynb"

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


def auto_grade_unit_12_8(env=None):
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
        "填空題 12.8.1", "練習題 12.8.1", "挑戰題 12.8.1",
        "填空題 12.8.2", "練習題 12.8.2", "挑戰題 12.8.2",
        "填空題 12.8.3", "練習題 12.8.3", "挑戰題 12.8.3",
        "填空題 12.8.4", "練習題 12.8.4", "挑戰題 12.8.4",
        "填空題 12.8.5", "練習題 12.8.5", "挑戰題 12.8.5",
        "填空題 12.8.6", "練習題 12.8.6", "挑戰題 12.8.6",
    )

    def _find_prev_fn(own_tag, fn_name):
        return _latest_cell(
            cells,
            lambda x: not _is_demo_cell(x)
            and own_tag not in _comment_lines(x["src"])
            and fn_name in x["top_names"],
        )

    def _verify_bound_fn(fn, fn_node, kind):
        """驗證手刻 lower_bound / upper_bound / first / last / exact。"""
        if not callable(fn):
            return False, "找不到可呼叫的二分搜尋函式！"
        if not _has_bsearch_structure(fn_node) or _uses_forbidden_shortcut(fn_node):
            return False, "請手刻 while 二分搜尋與 // 2（禁偷用 bisect / index / count / in）！"
        big = list(range(0, 4000, 2))
        if kind == "lower":
            cases = [
                ([], 5, 0, 150),
                ([5], 5, 0, 150),
                ([5], 4, 0, 150),
                ([5], 6, 1, 150),
                ([5, 12, 12, 12, 20], 12, 1, 150),
                ([5, 12, 12, 12, 20], 13, 4, 150),
                ([5, 12, 12, 12, 20], 0, 0, 150),
                ([5, 12, 12, 12, 20], 99, 5, 150),
                (big, 3998, 1999, 250),
                (big, 3999, 2000, 250),
            ]
        elif kind == "upper":
            cases = [
                ([], 5, 0, 150),
                ([5], 5, 1, 150),
                ([5], 4, 0, 150),
                ([5], 6, 1, 150),
                ([10, 25, 25, 25, 50], 25, 4, 150),
                ([10, 25, 25, 25, 50], 10, 1, 150),
                ([10, 25, 25, 25, 50], 0, 0, 150),
                ([10, 25, 25, 25, 50], 99, 5, 150),
                (big, 3998, 2000, 250),
                (big, 0, 1, 250),
            ]
        elif kind == "first":
            cases = [
                ([], 5, -1, 150),
                ([8], 8, 0, 150),
                ([8], 1, -1, 150),
                ([1, 2, 2, 2, 3, 4, 4, 5], 2, 1, 150),
                ([1, 2, 2, 2, 3, 4, 4, 5], 4, 5, 150),
                ([1, 2, 2, 2, 3, 4, 4, 5], 9, -1, 150),
                ([1, 2, 2, 2, 3, 4, 4, 5], 0, -1, 150),
                (big, 3998, 1999, 250),
                (big, 1, -1, 250),
            ]
        elif kind == "last":
            cases = [
                ([], 5, -1, 150),
                ([8], 8, 0, 150),
                ([8], 1, -1, 150),
                ([1, 5, 5], 0, -1, 150),
                ([5, 8, 8, 8, 8, 12], 8, 4, 150),
                ([5, 8, 8, 8, 8, 12], 5, 0, 150),
                ([5, 8, 8, 8, 8, 12], 12, 5, 150),
                ([5, 8, 8, 8, 8, 12], 9, -1, 150),
                (big, 3998, 1999, 250),
                (big, 1, -1, 250),
            ]
        else:  # exact
            cases = [
                ([], 10, -1, 150),
                ([99], 99, 0, 150),
                ([99], 100, -1, 150),
                ([99], 10, -1, 150),
                ([1, 3, 5, 7, 9], 1, 0, 150),
                ([1, 3, 5, 7, 9], 9, 4, 150),
                ([1, 3, 5, 7, 9], 4, -1, 150),
                (big, 3998, 1999, 250),
                (big, 1, -1, 250),
            ]
        for arr, x, exp, lim in cases:
            ok, ret, _, steps, _ = _call_fn_safe(fn, arr, x, max_steps=lim)
            if not ok:
                return False, "執行異常、死迴圈或超過 O(log N) 步數上限！"
            if not _is_int(ret) or ret != exp:
                return False, f"測資 target={x} 預期回傳 {exp}，實際 {ret!r}！"
        return True, "ok"

    def _chk_1281_fill(g):
        c = _find_work_cell("填空題 12.8.1", lambda x: "first_pos" in x["top_names"] and "last_pos" in x["top_names"])
        if c is None:
            return (False, "請完成 12-8-1 填空題（first_pos = 2, last_pos = 4）！")
        r = _run_cell_sandbox(c["tree"])
        if not r["ok"] or not _is_clean_output(r):
            return (False, "執行異常或輸出含多餘空行／空白！")
        fp, lp = r["env"].get("first_pos"), r["env"].get("last_pos")
        if not (_is_int(fp) and fp == 2 and _is_int(lp) and lp == 4):
            return (False, "數值 30 最左側索引為 2，最右側索引為 4！")
        return (True, "重複區間首尾索引標註正確！")

    def _chk_1281_prac(g):
        c = _find_work_cell("練習題 12.8.1", lambda x: "ns128" in x["top_names"])
        if c is None:
            return (False, "請完成 12-8-1 練習題（單迴圈記錄數值 4 首尾索引）！")
        if not _has_live_node(c["tree"], (ast.For, ast.While)):
            return (False, "請使用迴圈走訪 ns128 找出首度與最後索引！")
        for ovr, ef, el in (
            (None, 1, 4),
            ({"ns128": [4, 4, 4]}, 0, 2),
            ({"ns128": [1, 2, 4, 9]}, 2, 2),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            lines = r["trimmed"].split("\n")
            if len(lines) < 2:
                return (False, "請輸出兩行：首度出現與最後出現索引！")
            if ef not in _int_tokens(lines[0]) or el not in _int_tokens(lines[1]):
                return (False, f"預期首度出現={ef}、最後出現={el}！")
        return (True, "單迴圈定位重複元素首尾索引三組測資全過！")

    def _chk_1281_chal(g):
        c = _find_work_cell("挑戰題 12.8.1", lambda x: "arr128" in x["top_names"])
        if c is None:
            return (False, "請完成 12-8-1 挑戰題（計算初次 mid 命中索引）！")
        lt = _prune_dead_tree(c["tree"], keep_defs=True)
        has_half = any(
            isinstance(n, ast.BinOp)
            and isinstance(n.op, (ast.FloorDiv, ast.RShift))
            and isinstance(n.right, ast.Constant)
            and ((isinstance(n.op, ast.FloorDiv) and n.right.value == 2) or (isinstance(n.op, ast.RShift) and n.right.value == 1))
            for n in ast.walk(lt)
        )
        if not has_half:
            return (False, "請以 (l + r) // 2 動態計算初次 mid 索引！")
        for ovr, em, forb in (
            (None, 4, 5),
            ({"arr128": [1, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 3]}, 5, 4),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            ln0 = r["trimmed"].split("\n")[0]
            toks0 = _int_tokens(ln0)
            if em not in toks0 or forb in toks0:
                return (False, f"第 1 行初次計算 mid 應為 {em}！")
        return (True, "精確二分中央盲區演示兩組測資全過！")

    def _chk_1282_fill(g):
        c = _find_work_cell("填空題 12.8.2", lambda x: "find_lower_bound" in x["top_names"])
        if c is None:
            return (False, "請完成 12-8-2 填空題（find_lower_bound）！")
        r = _run_cell_sandbox(c["tree"])
        if not r["ok"]:
            return (False, "填空題執行異常！")
        ok, msg = _verify_bound_fn(r["env"].get("find_lower_bound"), _get_fn_def_node(c["tree"], "find_lower_bound"), "lower")
        if not ok:
            return (False, msg)
        return (True, "find_lower_bound 全套邊界與 N=2000 步數測試全過！")

    def _chk_1282_prac(g):
        c = _find_work_cell("練習題 12.8.2", lambda x: "thresholds" in x["top_names"])
        if c is None:
            return (False, "請完成 12-8-2 練習題（手刻 lower_bound 查詢）！")
        fn_node = _get_fn_def_node(c["tree"], "lower_bound")
        pre_env = None
        if fn_node is None:
            pc = _find_prev_fn("練習題 12.8.2", "lower_bound")
            if pc is not None:
                pr = _run_cell_sandbox(pc["tree"])
                fn_node = _get_fn_def_node(pc["tree"], "lower_bound")
                if pr["ok"] and callable(pr["env"].get("lower_bound")):
                    pre_env = {"lower_bound": pr["env"]["lower_bound"]}
        r0 = _run_cell_sandbox(c["tree"], pre_env=pre_env)
        if not r0["ok"]:
            return (False, "練習題執行異常！")
        ok, msg = _verify_bound_fn(r0["env"].get("lower_bound"), fn_node, "lower")
        if not ok:
            return (False, msg)
        for ovr, e20, e30, e100 in (
            (None, 1, 4, 6),
            ({"thresholds": [10, 20]}, 1, 2, 2),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, pre_env=pre_env)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            lines = r["trimmed"].split("\n")
            if len(lines) < 3:
                return (False, "請輸出三行查詢結果（>= 20、>= 30、>= 100）！")
            if e20 not in _int_tokens(lines[0]) or e30 not in _int_tokens(lines[1]) or e100 not in _int_tokens(lines[2]):
                return (False, f"預期索引依序為 {e20}, {e30}, {e100}！")
        return (True, "hand-rolled lower_bound 函式與輸出全過！")

    def _chk_1282_chal(g):
        c = _find_work_cell("挑戰題 12.8.2", lambda x: "exp_levels" in x["top_names"] and "cur_exp" in x["top_names"])
        if c is None:
            return (False, "請完成 12-8-2 挑戰題（lower_bound 找升級門檻）！")
        if _uses_forbidden_shortcut(c["tree"]):
            return (False, "請使用手刻 lower_bound（禁偷用 bisect / index / in）！")
        fn_node = _get_fn_def_node(c["tree"], "lower_bound")
        pre_env = None
        if fn_node is None:
            pc = _find_prev_fn("挑戰題 12.8.2", "lower_bound")
            if pc is not None:
                pr = _run_cell_sandbox(pc["tree"])
                fn_node = _get_fn_def_node(pc["tree"], "lower_bound")
                if pr["ok"] and callable(pr["env"].get("lower_bound")):
                    pre_env = {"lower_bound": pr["env"]["lower_bound"]}
        r0 = _run_cell_sandbox(c["tree"], pre_env=pre_env, max_steps=2000)
        if not r0["ok"]:
            return (False, "挑戰題執行異常！")
        ok_fn, msg_fn = _verify_bound_fn(r0["env"].get("lower_bound"), fn_node, "lower")
        if not ok_fn:
            return (False, msg_fn)
        for ovr, eidx, eexp, forb in (
            (None, 3, 700, 250),
            ({"exp_levels": [100, 250, 450, 700, 1000], "cur_exp": 250}, 1, 250, 700),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, pre_env=pre_env, max_steps=2000)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或疑似無窮迴圈！")
            toks = _int_tokens(r["trimmed"])
            if eidx not in toks or eexp not in toks or forb in toks:
                return (False, f"預期索引 {eidx}、經驗值 {eexp}（注意 lower_bound 為 >=）！")
        return (True, "遊戲升級門檻 lower_bound 兩組測資全過！")

    def _chk_1283_fill(g):
        c = _find_work_cell("填空題 12.8.3", lambda x: "my_upper_bound" in x["top_names"])
        if c is None:
            return (False, "請完成 12-8-3 填空題（my_upper_bound）！")
        r = _run_cell_sandbox(c["tree"])
        if not r["ok"]:
            return (False, "填空題執行異常！")
        ok, msg = _verify_bound_fn(r["env"].get("my_upper_bound"), _get_fn_def_node(c["tree"], "my_upper_bound"), "upper")
        if not ok:
            return (False, msg)
        return (True, "my_upper_bound 全套邊界與 N=2000 步數測試全過！")

    def _chk_1283_prac(g):
        c = _find_work_cell("練習題 12.8.3", lambda x: "ns15" in x["top_names"])
        if c is None:
            return (False, "請完成 12-8-3 練習題（手刻 upper_bound 查詢）！")
        fn_node = _get_fn_def_node(c["tree"], "upper_bound")
        pre_env = None
        if fn_node is None:
            pc = _find_prev_fn("練習題 12.8.3", "upper_bound")
            if pc is not None:
                pr = _run_cell_sandbox(pc["tree"])
                fn_node = _get_fn_def_node(pc["tree"], "upper_bound")
                if pr["ok"] and callable(pr["env"].get("upper_bound")):
                    pre_env = {"upper_bound": pr["env"]["upper_bound"]}
        r0 = _run_cell_sandbox(c["tree"], pre_env=pre_env)
        if not r0["ok"]:
            return (False, "練習題執行異常！")
        ok, msg = _verify_bound_fn(r0["env"].get("upper_bound"), fn_node, "upper")
        if not ok:
            return (False, msg)
        for ovr, e10, e20, e0 in (
            (None, 4, 6, 0),
            ({"ns15": [1, 2, 3]}, 3, 3, 0),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, pre_env=pre_env)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            lines = r["trimmed"].split("\n")
            if len(lines) < 3:
                return (False, "請輸出三行查詢結果（> 10、> 20、> 0）！")
            if e10 not in _int_tokens(lines[0]) or e20 not in _int_tokens(lines[1]) or e0 not in _int_tokens(lines[2]):
                return (False, f"預期索引依序為 {e10}, {e20}, {e0}！")
        return (True, "hand-rolled upper_bound 函式與輸出全過！")

    def _chk_1283_chal(g):
        c = _find_work_cell("挑戰題 12.8.3", lambda x: "prts128" in x["top_names"])
        if c is None:
            return (False, "請完成 12-8-3 挑戰題（upper_bound 找超標零件）！")
        if _uses_forbidden_shortcut(c["tree"]):
            return (False, "請使用手刻 upper_bound（禁偷用 bisect / index / in）！")
        fn_node = _get_fn_def_node(c["tree"], "upper_bound")
        pre_env = None
        if fn_node is None:
            pc = _find_prev_fn("挑戰題 12.8.3", "upper_bound")
            if pc is not None:
                pr = _run_cell_sandbox(pc["tree"])
                fn_node = _get_fn_def_node(pc["tree"], "upper_bound")
                if pr["ok"] and callable(pr["env"].get("upper_bound")):
                    pre_env = {"upper_bound": pr["env"]["upper_bound"]}
        r0 = _run_cell_sandbox(c["tree"], pre_env=pre_env, max_steps=2000)
        if not r0["ok"]:
            return (False, "挑戰題執行異常！")
        ok_fn, msg_fn = _verify_bound_fn(r0["env"].get("upper_bound"), fn_node, "upper")
        if not ok_fn:
            return (False, msg_fn)
        for ovr, eidx, esize, forb in (
            (None, 5, 51, 53),
            ({"prts128": [50, 50, 53, 55]}, 2, 53, 51),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, pre_env=pre_env, max_steps=2000)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或疑似無窮迴圈！")
            toks = _int_tokens(r["trimmed"])
            if eidx not in toks or esize not in toks or forb in toks:
                return (False, f"預期超標零件索引 {eidx}、尺寸 {esize}！")
        return (True, "超標零件 upper_bound 定位兩組測資全過！")

    def _chk_1284_fill(g):
        c = _find_work_cell("填空題 12.8.4", lambda x: "itms128" in x["top_names"] and "lft128" in x["top_names"])
        if c is None:
            return (False, "請完成 12-8-4 填空題（rght128 = len(itms128) - 1 與 while <=）！")
        if not _has_bsearch_structure(c["tree"]) or _uses_forbidden_shortcut(c["tree"]):
            return (False, "請手刻 while 二分搜尋與 // 2（禁偷用 bisect / index / in）！")
        for ovr, hit in (
            (None, True),
            ({"itms128": [1, 3, 5, 7]}, True),
            ({"itms128": [7]}, True),
            ({"itms128": [1, 3, 5, 9]}, False),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, max_steps=2000)
            if not r["ok"]:
                return (False, "執行異常或疑似無窮迴圈！")
            if hit:
                if not _is_clean_output(r) or "命中" not in r["trimmed"]:
                    return (False, "目標 7 存在（含最右與單元素）時必須命中（請檢查 rght128 與 <=）！")
            else:
                if r["trimmed"] != "":
                    return (False, "目標 7 不存在時不應印出命中訊息！")
        return (True, "雙閉區間邊界填空四組測資全過！")

    def _chk_1284_prac(g):
        c = _find_work_cell("練習題 12.8.4", lambda x: "search_single" in x["top_names"])
        if c is None:
            return (False, "請完成 12-8-4 練習題（search_single 函式）！")
        r = _run_cell_sandbox(c["tree"])
        if not r["ok"]:
            return (False, "練習題執行異常！")
        ok, msg = _verify_bound_fn(r["env"].get("search_single"), _get_fn_def_node(c["tree"], "search_single"), "exact")
        if not ok:
            return (False, msg)
        return (True, "search_single 全套單元素與空邊界測試全過！")

    def _chk_1284_chal(g):
        c = _find_work_cell("挑戰題 12.8.4", lambda x: "safe_bsearch" in x["top_names"])
        if c is None:
            return (False, "請完成 12-8-4 挑戰題（safe_bsearch 函式）！")
        r = _run_cell_sandbox(c["tree"])
        if not r["ok"]:
            return (False, "挑戰題執行異常！")
        ok, msg = _verify_bound_fn(r["env"].get("safe_bsearch"), _get_fn_def_node(c["tree"], "safe_bsearch"), "exact")
        if not ok:
            return (False, msg)
        return (True, "safe_bsearch 空串列零長度與全套邊界測試全過！")

    def _chk_1285_fill(g):
        c = _find_work_cell("填空題 12.8.5", lambda x: "first_match" in x["top_names"])
        if c is None:
            return (False, "請完成 12-8-5 填空題（first_match）！")
        r = _run_cell_sandbox(c["tree"])
        if not r["ok"]:
            return (False, "填空題執行異常！")
        ok, msg = _verify_bound_fn(r["env"].get("first_match"), _get_fn_def_node(c["tree"], "first_match"), "first")
        if not ok:
            return (False, msg)
        return (True, "first_match 全套邊界與存在性檢驗全過！")

    def _chk_1285_prac(g):
        c = _find_work_cell("練習題 12.8.5", lambda x: "find_first_occurrence" in x["top_names"])
        if c is None:
            return (False, "請完成 12-8-5 練習題（find_first_occurrence）！")
        r = _run_cell_sandbox(c["tree"])
        if not r["ok"]:
            return (False, "練習題執行異常！")
        ok, msg = _verify_bound_fn(r["env"].get("find_first_occurrence"), _get_fn_def_node(c["tree"], "find_first_occurrence"), "first")
        if not ok:
            return (False, msg)
        return (True, "find_first_occurrence 全套最左側定位測試全過！")

    def _chk_1285_chal(g):
        c = _find_work_cell("挑戰題 12.8.5", lambda x: "find_last_occurrence" in x["top_names"])
        if c is None:
            return (False, "請完成 12-8-5 挑戰題（find_last_occurrence）！")
        r = _run_cell_sandbox(c["tree"])
        if not r["ok"]:
            return (False, "挑戰題執行異常！")
        ok, msg = _verify_bound_fn(r["env"].get("find_last_occurrence"), _get_fn_def_node(c["tree"], "find_last_occurrence"), "last")
        if not ok:
            return (False, msg)
        return (True, "find_last_occurrence 全套最右側定位與負索引防禦全過！")

    def _chk_1286_fill(g):
        c = _find_work_cell("填空題 12.8.6", lambda x: "frq128" in x["top_names"] and "sc12" in x["top_names"])
        if c is None:
            return (False, "請完成 12-8-6 填空題（frq128 = ub - lb）！")
        if _uses_forbidden_shortcut(c["tree"]):
            return (False, "請使用 ub - lb 計算出現次數（禁偷用 .count() 或 bisect）！")
        calls = {"lb": 0, "ub": 0}
        def _ref_lb(arr, t):
            calls["lb"] += 1
            l, r = 0, len(arr) - 1
            ans = len(arr)
            while l <= r:
                m = (l + r) // 2
                if arr[m] >= t:
                    ans = m
                    r = m - 1
                else:
                    l = m + 1
            return ans
        def _ref_ub(arr, t):
            calls["ub"] += 1
            l, r = 0, len(arr) - 1
            ans = len(arr)
            while l <= r:
                m = (l + r) // 2
                if arr[m] > t:
                    ans = m
                    r = m - 1
                else:
                    l = m + 1
            return ans
        for ovr, exp in (
            (None, 4),
            ({"sc12": [10, 20, 20, 30], "tg_sc": 20}, 2),
            ({"sc12": [10, 20, 30], "tg_sc": 99}, 0),
        ):
            calls["lb"] = 0
            calls["ub"] = 0
            r = _run_cell_sandbox(c["tree"], overrides=ovr, pre_env={"lower_bound": _ref_lb, "upper_bound": _ref_ub})
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if calls["lb"] < 1 or calls["ub"] < 1:
                return (False, "請實際呼叫 lower_bound 與 upper_bound 並以 ub - lb 計算！")
            v = r["env"].get("frq128")
            if not _is_int(v) or v != exp:
                return (False, f"預期 frq128 = ub - lb = {exp}！")
        return (True, "ub - lb 區間個數統計三組測資全過！")

    def _get_lb_ub_env(own_tag, tree):
        lb_node = _get_fn_def_node(tree, "lower_bound")
        ub_node = _get_fn_def_node(tree, "upper_bound")
        pre = {}
        if lb_node is None:
            pc = _find_prev_fn(own_tag, "lower_bound")
            if pc is not None:
                pr = _run_cell_sandbox(pc["tree"])
                lb_node = _get_fn_def_node(pc["tree"], "lower_bound")
                if pr["ok"] and callable(pr["env"].get("lower_bound")):
                    pre["lower_bound"] = pr["env"]["lower_bound"]
        if ub_node is None:
            pc = _find_prev_fn(own_tag, "upper_bound")
            if pc is not None:
                pr = _run_cell_sandbox(pc["tree"])
                ub_node = _get_fn_def_node(pc["tree"], "upper_bound")
                if pr["ok"] and callable(pr["env"].get("upper_bound")):
                    pre["upper_bound"] = pr["env"]["upper_bound"]
        return lb_node, ub_node, (pre or None)

    def _chk_1286_prac(g):
        c = _find_work_cell("練習題 12.8.6", lambda x: "grds128" in x["top_names"] and "trgt" in x["top_names"])
        if c is None:
            return (False, "請完成 12-8-6 練習題（雙邊界差值批次統計）！")
        if _uses_forbidden_shortcut(c["tree"]):
            return (False, "禁止偷用 bisect / count / index / in！")
        lb_node, ub_node, pre_env = _get_lb_ub_env("練習題 12.8.6", c["tree"])
        r0 = _run_cell_sandbox(c["tree"], pre_env=pre_env, max_steps=4000)
        if not r0["ok"]:
            return (False, "練習題執行異常！")
        ok_lb, msg_lb = _verify_bound_fn(r0["env"].get("lower_bound"), lb_node, "lower")
        ok_ub, msg_ub = _verify_bound_fn(r0["env"].get("upper_bound"), ub_node, "upper")
        if not ok_lb:
            return (False, msg_lb)
        if not ok_ub:
            return (False, msg_ub)
        big = [10] * 1000 + [20] * 1000
        for ovr, exp, lim in (
            (None, [3, 2, 0], 4000),
            ({"grds128": [50, 60, 60, 60, 75, 80, 80, 90], "trgt": [50, 90]}, [1, 1], 4000),
            ({"grds128": big, "trgt": [10, 20, 30]}, [1000, 1000, 0], 1200),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, pre_env=pre_env, max_steps=lim)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常、死迴圈或非 O(log N) 步數超限！")
            if str(exp) not in r["trimmed"]:
                return (False, f"預期頻率清單 {exp}！")
        return (True, "雙邊界頻率統計（含 N=2000 步數驗證）全過！")

    def _chk_1286_chal(g):
        c = _find_work_cell("挑戰題 12.8.6", lambda x: "hght" in x["top_names"])
        if c is None:
            return (False, "請完成 12-8-6 挑戰題（O(log N) 閉區間人數統計）！")
        if _uses_forbidden_shortcut(c["tree"]):
            return (False, "禁止偷用 bisect / count / index / in！")
        lt_main = _prune_dead_tree(c["tree"], keep_defs=False)
        if any(isinstance(n, (ast.For, ast.ListComp, ast.GeneratorExp)) for n in ast.walk(lt_main)):
            return (False, "主程式請勿跑線性迴圈計數，請直接以 upper_bound - lower_bound 秒算！")
        lb_node, ub_node, pre_env = _get_lb_ub_env("挑戰題 12.8.6", c["tree"])
        r0 = _run_cell_sandbox(c["tree"], pre_env=pre_env, max_steps=4000)
        if not r0["ok"]:
            return (False, "挑戰題執行異常！")
        ok_lb, msg_lb = _verify_bound_fn(r0["env"].get("lower_bound"), lb_node, "lower")
        ok_ub, msg_ub = _verify_bound_fn(r0["env"].get("upper_bound"), ub_node, "upper")
        if not ok_lb:
            return (False, msg_lb)
        if not ok_ub:
            return (False, msg_ub)
        big = list(range(100, 2100))
        for ovr, exp_cnt, forb, lim in (
            (None, 5, 11, 4000),
            ({"hght": big}, 11, 5, 500),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, pre_env=pre_env, max_steps=lim)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常、死迴圈或非 O(log N) 步數超限！")
            ln0_toks = _int_tokens(r["trimmed"].split("\n")[0])
            if exp_cnt not in ln0_toks or forb in ln0_toks:
                return (False, f"第 1 行預期區間 [165, 175] 人數為 {exp_cnt}！")
        return (True, "閉區間 O(log N) 人數統計全過！")

    test_cases = [
        ("12-8-1", "範例題", "執行範例：精確二分在重複元素下之局限性", 5, ("demo_hidx",),
         lambda g: _check_demo(lambda c: "demo_hidx" in c["top_names"], {"demo_hidx": lambda v: _is_int(v) and v == 4})),
        ("12-8-1", "填空題", "重複數值最左與最右邊界定位", 5, ("first_pos", "last_pos"), _chk_1281_fill),
        ("12-8-1", "練習題", "單迴圈統計重複元素首尾索引", 5, ("ns128",), _chk_1281_prac),
        ("12-8-1", "挑戰題", "揭示精確二分命中中央之邊界盲區", 5, ("arr128",), _chk_1281_chal),

        ("12-8-2", "範例題", "執行範例：手刻 Lower Bound 示範", 4, ("demo_idx50", "demo_idx60"),
         lambda g: _check_demo(lambda c: "demo_lower_bound" in c["top_names"], {
             "demo_idx50": lambda v: _is_int(v) and v == 2,
             "demo_idx60": lambda v: _is_int(v) and v == 7,
         })),
        ("12-8-2", "填空題", "下邊界 >= 判定與向左逼近 r = m - 1", 4, ("find_lower_bound",), _chk_1282_fill),
        ("12-8-2", "練習題", "手刻 lower_bound 查詢及格與門檻索引", 4, ("lower_bound",), _chk_1282_prac),
        ("12-8-2", "挑戰題", "利用 lower_bound 定位下一個升級門檻", 4, ("exp_levels", "cur_exp"), _chk_1282_chal),

        ("12-8-3", "範例題", "執行範例：手刻 Upper Bound 示範", 4, ("demo_u_idx",),
         lambda g: _check_demo(lambda c: "demo_upper_bound" in c["top_names"], {"demo_u_idx": lambda v: _is_int(v) and v == 4})),
        ("12-8-3", "填空題", "Upper Bound 嚴格大於 > 判定", 4, ("my_upper_bound",), _chk_1283_fill),
        ("12-8-3", "練習題", "手刻 upper_bound 查詢第一個超越目標者", 4, ("upper_bound",), _chk_1283_prac),
        ("12-8-3", "挑戰題", "upper_bound 精準鎖定超標零件位置", 4, ("prts128",), _chk_1283_chal),

        ("12-8-4", "範例題", "執行範例：雙閉區間防禦規範演示", 4, ("demo_fi128",),
         lambda g: _check_demo(lambda c: "demo_fi128" in c["top_names"], {"demo_fi128": lambda v: _is_int(v) and v == 4})),
        ("12-8-4", "填空題", "雙閉區間 len - 1 與 while <= 邊界規範", 4, ("lft128", "rght128"), _chk_1284_fill),
        ("12-8-4", "練習題", "單元素邊界極限二分驗證", 4, ("single",), _chk_1284_prac),
        ("12-8-4", "挑戰題", "空串列零長度雙閉區間零崩潰防禦", 4, ("empty_list",), _chk_1284_chal),

        ("12-8-5", "範例題", "執行範例：重複元素最左側索引定位函數", 4, ("demo_fidx0",),
         lambda g: _check_demo(lambda c: "demo_find_first_occurrence" in c["top_names"], {"demo_fidx0": lambda v: _is_int(v) and v == 2})),
        ("12-8-5", "填空題", "最左側定位存在性 pos < len 與 == 檢驗", 4, ("first_match",), _chk_1285_fill),
        ("12-8-5", "練習題", "find_first_occurrence 最左側索引查詢", 4, ("find_first_occurrence",), _chk_1285_prac),
        ("12-8-5", "挑戰題", "find_last_occurrence 最右側索引查詢實作", 4, ("find_last_occurrence",), _chk_1285_chal),

        ("12-8-6", "範例題", "執行範例：Upper - Lower 秒殺元素個數統計", 4, ("demo_lb", "demo_ub", "demo_c128"),
         lambda g: _check_demo(lambda c: "demo_c128" in c["top_names"], {
             "demo_lb": lambda v: v == 1,
             "demo_ub": lambda v: v == 7,
             "demo_c128": lambda v: v == 6,
         })),
        ("12-8-6", "填空題", "極速區間個數統計公式 ub - lb", 4, ("frq128",), _chk_1286_fill),
        ("12-8-6", "練習題", "雙邊界差值批次統計目標頻率", 4, ("grds128", "trgt"), _chk_1286_prac),
        ("12-8-6", "挑戰題", "O(log N) 區間查詢統計落在閉區間內之總人數", 4, ("hght",), _chk_1286_chal),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 Lower / Upper Bound 邊界二分搜尋，重複元素秒定位！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，上下界收斂與差一防禦觀念清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 12-8：二分搜尋法手刻演算法二：邊界二分搜尋（Lower / Upper Bound） —— 自動評分報告")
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
        "unit": "12-8",
        "unit_title": "二分搜尋法手刻演算法二：邊界二分搜尋（Lower / Upper Bound）",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_12_8.py",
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
auto_grade_unit_12_8()

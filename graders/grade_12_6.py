# ==============================================================================
# 🧪 《PythAPCS123》單元 12-6：線性搜尋與 index() 例外防範 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_12_6.py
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
NOTEBOOK_FILE = "PythAPCS123_12-6_linear_search_and_index_defense.ipynb"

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


def auto_grade_unit_12_6(env=None):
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
        "填空題 12.6.1", "練習題 12.6.1", "挑戰題 12.6.1",
        "填空題 12.6.2", "練習題 12.6.2", "挑戰題 12.6.2",
        "填空題 12.6.3", "練習題 12.6.3", "挑戰題 12.6.3",
        "填空題 12.6.4", "練習題 12.6.4", "挑戰題 12.6.4",
        "填空題 12.6.5", "練習題 12.6.5", "挑戰題 12.6.5",
        "填空題 12.6.6", "練習題 12.6.6", "挑戰題 12.6.6",
    )

    def _has_try_value_error(tree):
        lt = _prune_dead_tree(tree, keep_defs=True)
        for n in ast.walk(lt):
            if isinstance(n, ast.Try):
                for h in n.handlers:
                    if isinstance(h.type, ast.Name) and h.type.id == "ValueError":
                        return True
                    if isinstance(h.type, ast.Tuple) and any(
                        isinstance(e, ast.Name) and e.id == "ValueError" for e in h.type.elts
                    ):
                        return True
        return False

    def _has_live_in_cmp(tree):
        lt = _prune_dead_tree(tree, keep_defs=True)
        return any(
            isinstance(n, ast.Compare) and any(isinstance(op, (ast.In, ast.NotIn)) for op in n.ops)
            for n in ast.walk(lt)
        )

    def _chk_1261_fill(g):
        c = _find_work_cell("填空題 12.6.1", lambda x: "match_idx" in x["top_names"] and "fruits" in x["top_names"])
        if c is None:
            return (False, "請完成 12-6-1 填空題（fruits[i] == tg_frt 與 break）！")
        if not _has_live_node(c["tree"], ast.Break):
            return (False, "命中目標後請務必使用 break 立即中斷迴圈！")
        for ovr, exp in (
            (None, 2),
            ({"fruits": ["x", "cherry", "y", "cherry"], "tg_frt": "cherry"}, 1),
            ({"fruits": ["a", "b"], "tg_frt": "z"}, None),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if r["env"].get("match_idx") != exp or (exp is not None and not _is_int(r["env"].get("match_idx"))):
                return (False, f"預期 match_idx={exp!r}（重複時須取第一個索引並 break）！")
        return (True, "循序搜尋與 break 中斷驗證通過！")

    def _chk_1261_prac(g):
        c = _find_work_cell("練習題 12.6.1", lambda x: "raw_dt" in x["top_names"] and "tg126" in x["top_names"])
        if c is None:
            return (False, "請完成 12-6-1 練習題（for 迴圈線性搜尋並輸出比對次數與索引）！")
        if not _has_live_node(c["tree"], ast.For):
            return (False, "請使用 for 迴圈逐一比對線性搜尋！")
        for ovr, exp_cnt, exp_pos in (
            (None, 3, "2"),
            ({"raw_dt": [10, 20, 30], "tg126": 999}, 3, "找不到"),
            ({"raw_dt": [77, 88, 99], "tg126": 77}, 1, "0"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            out = r["trimmed"]
            lines = out.split("\n")
            if len(lines) < 2:
                return (False, "請輸出兩行：比對次數與目標索引！")
            if str(exp_cnt) not in lines[0] or _int_tokens(lines[0]) != [exp_cnt]:
                return (False, f"比對次數應為 {exp_cnt}！")
            if exp_pos == "找不到":
                if "找不到" not in lines[1]:
                    return (False, "目標不存在時應印出「找不到」！")
            else:
                if "找不到" in lines[1] or _int_tokens(lines[1]) != [int(exp_pos)]:
                    return (False, f"目標索引應為 {exp_pos}！")
        return (True, "線性搜尋比對次數與目標索引三組測資全過！")

    def _chk_1261_chal(g):
        c = _find_work_cell("挑戰題 12.6.1", lambda x: "tmps" in x["top_names"])
        if c is None:
            return (False, "請完成 12-6-1 挑戰題（找出首次超過 30 度的水溫與索引）！")
        if not _has_live_node(c["tree"], (ast.For, ast.While)):
            return (False, "請使用迴圈進行線性搜尋！")
        for ovr, exp_pair, forbidden_toks in (
            (None, (31, 4), (32, 6)),
            ({"tmps": [28, 30, 29, 30]}, None, ()),
            ({"tmps": [30, 35, 40]}, (35, 1), (40, 2)),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            out = r["trimmed"]
            lines = out.split("\n")
            if len(lines) != 1:
                return (False, "命中首次超標或無超標時請只印出 1 行結果（確認有 break）！")
            if exp_pair is None:
                if "水溫安全無超標" not in out:
                    return (False, "30 度不算超過 30 度，未超標時應印出「水溫安全無超標」！")
            else:
                t_val, idx_val = exp_pair
                if "水溫安全無超標" in out:
                    return (False, "已有超過 30 度水溫，不應印出「水溫安全無超標」！")
                toks = _int_tokens(out)
                if t_val not in toks or idx_val not in toks:
                    return (False, f"應印出首次超標溫度 {t_val} 與索引 {idx_val}！")
                if any(f in toks for f in forbidden_toks):
                    return (False, "找到第一個超過 30 度後請立即 break，不可印出後續超標水溫！")
        return (True, "首次超標水溫搜尋三組測資全過！")

    def _chk_1262_fill(g):
        c = _find_work_cell("填空題 12.6.2", lambda x: "wrstcsstps" in x["top_names"])
        if c is None:
            return (False, "請完成 12-6-2 填空題（wrstcsstps = data_size）！")
        for ovr, exp in ((None, 120), ({"data_size": 375}, 375)):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            v = r["env"].get("wrstcsstps")
            if not _is_int(v) or v != exp:
                return (False, f"請使用變數 data_size 設定最差情況比對次數（預期 {exp}）！")
        return (True, "最差情況比對次數推導正確！")

    def _chk_1262_prac(g):
        c = _find_work_cell("練習題 12.6.2", lambda x: "test_arr" in x["top_names"] and "targets" in x["top_names"])
        if c is None:
            return (False, "請完成 12-6-2 練習題（統計各目標比對次數清單）！")
        if not _has_live_node(c["tree"], (ast.For, ast.While), keep_defs=True):
            return (False, "請使用迴圈計算比對次數！")
        for ovr, exp in (
            (None, [1, 4, 5]),
            ({"test_arr": [1, 2, 3], "targets": [2, 99]}, [2, 3]),
            ({"test_arr": [9, 8, 7, 6], "targets": [6, 9, 0]}, [4, 1, 4]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if str(exp) not in r["trimmed"]:
                return (False, f"預期比對次數清單 {exp}！")
        return (True, "多重目標比對次數統計三組測資全過！")

    def _chk_1262_chal(g):
        c = _find_work_cell("挑戰題 12.6.2", lambda x: "ids" in x["top_names"])
        if c is None:
            return (False, "請完成 12-6-2 挑戰題（計算查詢全體 ID 之平均比對次數）！")
        lt = _prune_dead_tree(c["tree"], keep_defs=True)
        has_real_loop = any(
            isinstance(n, (ast.For, ast.While))
            and not (len(n.body) == 1 and isinstance(n.body[0], ast.Pass))
            for n in ast.walk(lt)
        )
        if not has_real_loop:
            return (False, "請以有效迴圈模擬查詢所有 ID 並計算平均比對次數！")
        for ovr, exp in (
            (None, 3.5),
            ({"ids": [1, 2, 3, 4]}, 2.5),
            ({"ids": [10, 20, 30, 40, 50, 60, 70, 80]}, 4.5),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            decs = set(re.findall(r"\d+\.\d+", r["trimmed"]))
            if decs != {f"{exp:.1f}"}:
                return (False, f"預期僅印出平均比對次數 {exp:.1f}！")
        return (True, "均等機率平均比對次數三組測資全過！")

    def _chk_1263_fill(g):
        c = _find_work_cell("填空題 12.6.3", lambda x: "gadgets" in x["top_names"])
        if c is None:
            return (False, "請完成 12-6-3 填空題（try-except ValueError 搭配 gadgets.index）！")
        if not (_has_try_value_error(c["tree"]) and _has_live_method_call(c["tree"], "gadgets", "index")):
            return (False, "請使用 try-except ValueError 攔截 gadgets.index(qry)！")
        for ovr, found, idx in (
            (None, False, None),
            ({"qry": "tablet"}, True, 1),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if found:
                if "安全防護" in r["trimmed"] or _int_tokens(r["trimmed"]) != [idx]:
                    return (False, f"存在時應印出索引 {idx}！")
            else:
                if "安全防護" not in r["trimmed"]:
                    return (False, "不存在時應由 except ValueError 攔截並印出安全防護訊息！")
        return (True, "try-except ValueError 攔截 .index() 驗證通過！")

    def _chk_1263_prac(g):
        c = _find_work_cell("練習題 12.6.3", lambda x: "codes" in x["top_names"] and "qry126" in x["top_names"])
        if c is None:
            return (False, "請完成 12-6-3 練習題（try-except ValueError 安全代碼查詢）！")
        if not (_has_try_value_error(c["tree"]) and _has_live_call(c["tree"], "index")):
            return (False, "請明確使用 try...except ValueError 與 .index()！")
        for ovr, exp_idx in (
            (None, 1),
            ({"codes": ["C101", "C102"], "qry126": "C999"}, None),
            ({"codes": ["A", "B", "C", "D"], "qry126": "D"}, 3),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            out = r["trimmed"]
            if exp_idx is None:
                if "查無此代碼" not in out or "找到代碼於索引" in out:
                    return (False, "查無代碼時應印出「查無此代碼」！")
            else:
                if "查無此代碼" in out or _int_tokens(out) != [exp_idx]:
                    return (False, f"找到代碼時應僅印出索引 {exp_idx}！")
        return (True, "安全代碼查詢三組測資全過！")

    def _chk_1263_chal(g):
        c = _find_work_cell("挑戰題 12.6.3", lambda x: "check_ip_index" in x["top_names"])
        if c is None:
            return (False, "請完成 12-6-3 挑戰題（實作 check_ip_index 函式）！")
        fn_node = _get_fn_def_node(c["tree"], "check_ip_index")
        if fn_node is None or not (_has_try_value_error(ast.Module(body=fn_node.body, type_ignores=[])) and _has_live_call(ast.Module(body=fn_node.body, type_ignores=[]), "index")):
            return (False, "check_ip_index 內請使用 try-except ValueError 搭配 .index()！")
        r = _run_cell_sandbox(c["tree"])
        fn = r["env"].get("check_ip_index") if r["ok"] else None
        if not callable(fn):
            return (False, "找不到可呼叫的 check_ip_index 函式！")
        for args, exp in (
            ((["A", "B", "C"], "B"), 1),
            ((["A", "B", "C"], "Z"), "DENIED"),
            (([], "A"), "DENIED"),
        ):
            ok, ret, _, _, _ = _call_fn_safe(fn, *args)
            if not ok or ret != exp or (type(exp) is int and not _is_int(ret)):
                return (False, f"check_ip_index{args} 預期回傳 {exp!r}，實際 {ret!r}！")
        return (True, "check_ip_index 白名單驗證函式全過！")

    def _chk_1264_fill(g):
        c = _find_work_cell("填空題 12.6.4", lambda x: "stu126" in x["top_names"] and "query_name" in x["top_names"])
        if c is None:
            return (False, "請完成 12-6-4 填空題（先 in 檢查、後 index 取值）！")
        if not (_has_live_in_cmp(c["tree"]) and _has_live_call(c["tree"], "index")):
            return (False, "請使用 if query_name in stu126 搭配 stu126.index(query_name)！")
        for ovr, exp in (
            (None, 2),
            ({"query_name": "Zoe"}, -1),
            ({"query_name": "Leo"}, 0),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            v = r["env"].get("result_idx")
            if not _is_int(v) or v != exp:
                return (False, f"預期 result_idx={exp}！")
        return (True, "先 in 檢查、後 index 取值雙重防線驗證通過！")

    def _chk_1264_prac(g):
        c = _find_work_cell("練習題 12.6.4", lambda x: "vip_mmbr" in x["top_names"] and "check_id" in x["top_names"])
        if c is None:
            return (False, "請完成 12-6-4 練習題（VIP 會員安全排位檢核）！")
        if not (_has_live_in_cmp(c["tree"]) and _has_live_call(c["tree"], "index")):
            return (False, "請使用 in 與 .index() 進行安全查詢！")
        for ovr, exp_idx in (
            (None, 2),
            ({"vip_mmbr": [1001, 1008], "check_id": 9999}, None),
            ({"vip_mmbr": [55, 66, 77], "check_id": 55}, 0),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            out = r["trimmed"]
            if exp_idx is None:
                if "非會員" not in out or "會員存在" in out:
                    return (False, "非會員應印出「非會員，拒絕入場」！")
            else:
                if "非會員" in out or _int_tokens(out) != [exp_idx]:
                    return (False, f"會員排位應為 {exp_idx}！")
        return (True, "VIP 會員排位安全檢核三組測資全過！")

    def _chk_1264_chal(g):
        c = _find_work_cell("挑戰題 12.6.4", lambda x: "symbols" in x["top_names"] and "guesses" in x["top_names"])
        if c is None:
            return (False, "請完成 12-6-4 挑戰題（密室符號猜測安全驗證）！")
        if not (_has_live_in_cmp(c["tree"]) and _has_live_call(c["tree"], "index") and _has_live_node(c["tree"], ast.For)):
            return (False, "請以迴圈搭配 in 與 .index() 安全檢查每個符號！")
        for ovr, exp_lines in (
            (None, [("sun", "2"), ("fire", "未知"), ("star", "0")]),
            ({"symbols": ["a", "b", "c"], "guesses": ["c", "x"]}, [("c", "2"), ("x", "未知")]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            lines = r["trimmed"].split("\n")
            if len(lines) != len(exp_lines):
                return (False, f"預期輸出 {len(exp_lines)} 行，實際 {len(lines)} 行！")
            for ln, (sym, tok) in zip(lines, exp_lines):
                if sym not in ln or tok not in ln:
                    return (False, f"符號 {sym} 預期包含 {tok}！")
        return (True, "密室符號安全驗證兩組測資全過！")

    def _chk_1265_fill(g):
        c = _find_work_cell("填空題 12.6.5", lambda x: "find_first_negative" in x["top_names"])
        if c is None:
            return (False, "請完成 12-6-5 填空題（find_first_negative 函式）！")
        r = _run_cell_sandbox(c["tree"])
        fn = r["env"].get("find_first_negative") if r["ok"] else None
        if not callable(fn):
            return (False, "找不到可呼叫的 find_first_negative 函式！")
        for arr, exp in (
            ([10, 25, -3, 8, -12, 40], 2),
            ([0, 5, 10], -1),
            ([0, -1, 2], 1),
            ([], -1),
        ):
            ok, ret, _, _, _ = _call_fn_safe(fn, arr)
            if not ok or not _is_int(ret) or ret != exp:
                return (False, f"find_first_negative({arr}) 預期 {exp}，實際 {ret!r}！")
        return (True, "find_first_negative 四組邊界測資全過！")

    def _chk_1265_prac(g):
        c = _find_work_cell("練習題 12.6.5", lambda x: "search_even" in x["top_names"])
        if c is None:
            return (False, "請完成 12-6-5 練習題（search_even 函式）！")
        r = _run_cell_sandbox(c["tree"])
        fn = r["env"].get("search_even") if r["ok"] else None
        if not callable(fn):
            return (False, "找不到可呼叫的 search_even 函式！")
        for arr, exp in (
            ([7, 13, 9, 14, 21, 8], 3),
            ([1, 3, 5, 7], -1),
            ([1, 0, 3], 1),
            ([3, -4, 6], 1),
            ([], -1),
        ):
            ok, ret, _, _, _ = _call_fn_safe(fn, arr)
            if not ok or not _is_int(ret) or ret != exp:
                return (False, f"search_even({arr}) 預期 {exp}，實際 {ret!r}！")
        return (True, "search_even 五組邊界測資全過！")

    def _chk_1265_chal(g):
        c = _find_work_cell("挑戰題 12.6.5", lambda x: "find_first_urgent" in x["top_names"])
        if c is None:
            return (False, "請完成 12-6-5 挑戰題（find_first_urgent 函式）！")
        r = _run_cell_sandbox(c["tree"])
        fn = r["env"].get("find_first_urgent") if r["ok"] else None
        if not callable(fn):
            return (False, "找不到可呼叫的 find_first_urgent 函式！")
        for arr, exp in (
            (["Hello", "Good morning", "URGENT: server down!", "URGENT: backup failed"], 2),
            (["urgent lowercase", "ok"], -1),
            (["URGENT first"], 0),
            (["a", "b", "URGENT"], 2),
            ([], -1),
        ):
            ok, ret, _, _, _ = _call_fn_safe(fn, arr)
            if not ok or not _is_int(ret) or ret != exp:
                return (False, f"find_first_urgent({arr}) 預期 {exp}，實際 {ret!r}！")
        return (True, "find_first_urgent 五組邊界測資全過！")

    def _chk_1266_fill(g):
        c = _find_work_cell("填空題 12.6.6", lambda x: "fld_indc" in x["top_names"] and "clss_sc" in x["top_names"])
        if c is None:
            return (False, "請完成 12-6-6 填空題（列表生成式收集不及格索引）！")
        if not (_has_live_node(c["tree"], ast.ListComp) and _has_live_call(c["tree"], "enumerate")):
            return (False, "請使用列表生成式搭配 enumerate() 收集索引！")
        for ovr, exp in (
            (None, [1, 3, 5]),
            ({"clss_sc": [60, 59, 61, 0]}, [1, 3]),
            ({"clss_sc": [60, 70, 80]}, []),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if r["env"].get("fld_indc") != exp:
                return (False, f"預期 fld_indc={exp}（注意 60 分為及格）！")
        return (True, "不及格索引列表生成式三組測資全過！")

    def _chk_1266_prac(g):
        c = _find_work_cell("練習題 12.6.6", lambda x: "ns126" in x["top_names"] and "tg11" in x["top_names"])
        if c is None:
            return (False, "請完成 12-6-6 練習題（收集所有匹配索引與出現次數）！")
        for ovr, exp in (
            (None, [1, 3, 5]),
            ({"ns126": [10, 20, 30], "tg11": 99}, []),
            ({"ns126": [7, 7, 1, 7], "tg11": 7}, [0, 1, 3]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            out = r["trimmed"]
            if not exp:
                if "完全無匹配項目" not in out or "匹配索引" in out:
                    return (False, "無匹配時應印出「完全無匹配項目」！")
            else:
                lines = out.split("\n")
                if "完全無匹配項目" in out or len(lines) < 2:
                    return (False, f"有匹配時應印出兩行：匹配索引 {exp} 與出現次數 {len(exp)}！")
                if str(exp) not in lines[0] or _int_tokens(lines[1]) != [len(exp)]:
                    return (False, f"預期第 1 行含匹配索引 {exp}、第 2 行含次數 {len(exp)}！")
        return (True, "多重目標索引收集三組測資全過！")

    def _chk_1266_chal(g):
        c = _find_work_cell("挑戰題 12.6.6", lambda x: "rnfl" in x["top_names"])
        if c is None:
            return (False, "請完成 12-6-6 挑戰題（收集無雨日與強降雨日索引）！")
        for ovr, exp_z, exp_h in (
            (None, [0, 2, 4, 5], [3]),
            ({"rnfl": [0, 29, 30, 50]}, [0], [2, 3]),
            ({"rnfl": [1, 2, 3]}, [], []),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            lines = r["trimmed"].split("\n")
            if len(lines) < 2:
                return (False, "請分兩行依序印出無雨日與強降雨日索引清單！")
            if str(exp_z) not in lines[0] or (exp_z != exp_h and str(exp_h) in lines[0]):
                return (False, f"第 1 行應印出無雨日索引清單 {exp_z}！")
            if str(exp_h) not in lines[1] or (exp_z != exp_h and str(exp_z) in lines[1]):
                return (False, f"第 2 行應印出強降雨日索引清單 {exp_h}（注意 30 算強降雨）！")
        return (True, "無雨日與強降雨日索引收集三組測資全過！")

    test_cases = [
        ("12-6-1", "範例題", "執行範例：線性搜尋基礎原理演示", 5, ("demo_fidx",),
         lambda g: _check_demo(lambda c: "demo_fidx" in c["top_names"], {"demo_fidx": lambda v: _is_int(v) and v == 4})),
        ("12-6-1", "填空題", "循序搜尋特定元素與 break 中斷", 5, ("match_idx",), _chk_1261_fill),
        ("12-6-1", "練習題", "統計比對次數與定位目標索引", 5, ("raw_dt", "tg126"), _chk_1261_prac),
        ("12-6-1", "挑戰題", "線性搜尋首次水溫超標時間點", 5, ("tmps",), _chk_1261_chal),

        ("12-6-2", "範例題", "執行範例：線性搜尋三種情況比對次數實測", 4, ("demo_bst", "demo_wend"),
         lambda g: _check_demo(lambda c: "demo_count_comparisons" in c["top_names"], {
             "demo_bst": lambda v: v == 1,
             "demo_wend": lambda v: v == 8,
             "demo_wnn": lambda v: v == 8,
             "demo_astps": lambda v: _is_num(v) and abs(v - 4.5) < 1e-9,
         })),
        ("12-6-2", "填空題", "線性搜尋最差情況比對次數推導", 4, ("wrstcsstps",), _chk_1262_fill),
        ("12-6-2", "練習題", "多重目標各自搜尋比對步數統計", 4, ("test_arr", "targets"), _chk_1262_prac),
        ("12-6-2", "挑戰題", "均等機率下全體 ID 之平均搜尋步數", 4, ("ids",), _chk_1262_chal),

        ("12-6-3", "範例題", "執行範例：list.index() 成功與例外攔截", 4, ("demo_ibob",),
         lambda g: _check_demo(lambda c: "demo_ibob" in c["top_names"], {"demo_ibob": lambda v: _is_int(v) and v == 1}, ["捕捉到系統崩潰警報"])),
        ("12-6-3", "填空題", "try-except 攔截 index() 之 ValueError", 4, ("gadgets",), _chk_1263_fill),
        ("12-6-3", "練習題", "例外處理安全代碼查詢實作", 4, ("codes",), _chk_1263_prac),
        ("12-6-3", "挑戰題", "設計白名單安全 IP 驗證函數", 4, ("check_ip_index",), _chk_1263_chal),

        ("12-6-4", "範例題", "執行範例：先 in 檢查後 index 取值雙重防線", 4, ("demo_i126",),
         lambda g: _check_demo(lambda c: "demo_i126" in c["top_names"], {}, ["第 1 號貨架", "目前缺貨中"])),
        ("12-6-4", "填空題", "成員檢查 in 防禦取值雙重防線", 4, ("result_idx",), _chk_1264_fill),
        ("12-6-4", "練習題", "VIP 會員安全排位檢核", 4, ("vip_mmbr",), _chk_1264_prac),
        ("12-6-4", "挑戰題", "密室逃脫符號猜測安全驗證", 4, ("symbols",), _chk_1264_chal),

        ("12-6-5", "範例題", "執行範例：標準手刻線性搜尋函數", 4, ("demo_res1", "demo_res2"),
         lambda g: _check_demo(lambda c: "demo_linear_search" in c["top_names"], {
             "demo_res1": lambda v: _is_int(v) and v == 2,
             "demo_res2": lambda v: _is_int(v) and v == -1,
         })),
        ("12-6-5", "填空題", "手刻條件搜尋回傳第一個負數索引", 4, ("find_first_negative",), _chk_1265_fill),
        ("12-6-5", "練習題", "手刻函數搜尋第一個偶數或回傳 -1", 4, ("search_even",), _chk_1265_prac),
        ("12-6-5", "挑戰題", "手刻函數搜尋第一則緊急警報關鍵字", 4, ("find_first_urgent",), _chk_1265_chal),

        ("12-6-6", "範例題", "執行範例：多重目標搜尋收集全部匹配索引", 4, ("demo_aindc", "demo_qindc"),
         lambda g: _check_demo(lambda c: "demo_aindc" in c["top_names"], {
             "demo_aindc": lambda v: v == [1, 3, 5],
             "demo_qindc": lambda v: v == [1, 3, 5],
         })),
        ("12-6-6", "填空題", "列表生成式收集不及格座號索引清單", 4, ("fld_indc",), _chk_1266_fill),
        ("12-6-6", "練習題", "收集全部匹配目標索引與次數統計", 4, ("matches",), _chk_1266_prac),
        ("12-6-6", "挑戰題", "收集完全無雨日與強降雨日之索引清單", 4, ("rnfl",), _chk_1266_chal),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通線性搜尋與 index() 例外防範，考場零崩潰！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，搜尋防禦與條件走訪觀念清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 12-6：線性搜尋與 index() 例外防範 —— 自動評分報告")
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
        "unit": "12-6",
        "unit_title": "線性搜尋與 index() 例外防範",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_12_6.py",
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
auto_grade_unit_12_6()

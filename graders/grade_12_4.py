# ==============================================================================
# 🧪 《PythAPCS123》單元 12-4：匿名函數 lambda 與多準則複合鍵值排序 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_12_4.py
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
NOTEBOOK_FILE = "PythAPCS123_12-4_numeric_types_int_and_float.ipynb"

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


def auto_grade_unit_12_4(env=None):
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
        nt = ast.Module(body=_prune_dead_stmts(tree.body, keep_defs=keep_defs), type_ignores=[])
        return nt

    class _StepLimitError(Exception):
        pass

    def _value_to_ast(val):
        try:
            return ast.parse(repr(val), mode="eval").body
        except Exception:
            return None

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

    def _run_cell_sandbox(tree, overrides=None, max_steps=50000, spy_sorted=False, spy_id=False, spy_enum=False):
        buf = io.StringIO()
        ovr_copy = copy.deepcopy(overrides) if overrides else None
        exec_tree, applied = _build_override_tree(tree, ovr_copy)

        def _fake_print(*args, sep=" ", end="\n", file=None, flush=False):
            buf.write(sep.join(str(a) for a in args) + end)

        def _fake_input(*args, **kwargs):
            raise EOFError("stdin blocked in grader sandbox")

        sorted_calls = []
        id_calls = []
        enum_calls = []

        orig_sorted = sorted
        orig_id = id
        orig_enum = enumerate

        def _spy_sorted(*args, **kwargs):
            res = orig_sorted(*args, **kwargs)
            arg0 = args[0] if args else None
            try:
                arg0_len = len(arg0) if arg0 is not None else -1
            except Exception:
                arg0_len = -1
            arg0_items = list(arg0) if isinstance(arg0, (list, tuple)) else None
            sorted_calls.append({
                "args": args,
                "key": kwargs.get("key"),
                "reverse": kwargs.get("reverse", False),
                "arg0_id": orig_id(arg0) if args else None,
                "arg0_len": arg0_len,
                "arg0_items": arg0_items,
                "ret_id": orig_id(res),
            })
            return res

        def _spy_id(obj):
            id_calls.append(orig_id(obj))
            return orig_id(obj)

        def _spy_enum(iterable, start=0):
            enum_calls.append(orig_id(iterable))
            return orig_enum(iterable, start=start)

        ns = {
            "__name__": "__main__",
            "print": _fake_print,
            "input": _fake_input,
        }
        if spy_sorted:
            ns["sorted"] = _spy_sorted
        if spy_id:
            ns["id"] = _spy_id
        if spy_enum:
            ns["enumerate"] = _spy_enum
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
        err = None
        try:
            code = compile(exec_tree, "<student_cell>", "exec")
            sys.settrace(_tracer)
            exec(code, ns)
        except Exception as exc:
            err = exc
        finally:
            sys.settrace(old_trace)

        out = buf.getvalue()
        if out.endswith("\n"):
            trimmed = out[:-1]
        else:
            trimmed = out
        lines = trimmed.splitlines() if trimmed else []
        return {
            "ok": err is None,
            "env": ns,
            "out": out,
            "trimmed": trimmed,
            "lines": lines,
            "err": err,
            "applied": applied,
            "override_refs": ovr_copy or {},
            "sorted_calls": sorted_calls,
            "id_calls": id_calls,
            "enum_calls": enum_calls,
        }

    def _no_trailing_ws(res):
        if not res["lines"]:
            return True
        return all(ln == ln.rstrip() for ln in res["lines"])

    def _is_clean_output(res):
        if res["err"] is not None:
            return False
        t = res["trimmed"]
        if not t:
            return False
        if t.endswith("\n") or t.startswith("\n"):
            return False
        raw_lines = t.split("\n")
        return all(ln != "" and ln == ln.rstrip() for ln in raw_lines)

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

    def _has_sort_assign_trap(tree, var_name):
        lt = _prune_dead_tree(tree)
        for n in ast.walk(lt):
            if isinstance(n, ast.Assign):
                if (
                    isinstance(n.value, ast.Call)
                    and isinstance(n.value.func, ast.Attribute)
                    and n.value.func.attr == "sort"
                    and isinstance(n.value.func.value, ast.Name)
                    and n.value.func.value.id == var_name
                ):
                    return True
        return False

    def _has_live_lambda_key(tree):
        for c in _get_live_calls(tree):
            is_sort = (
                (isinstance(c.func, ast.Name) and c.func.id == "sorted")
                or (isinstance(c.func, ast.Attribute) and c.func.attr == "sort")
            )
            if is_sort:
                for kw in c.keywords:
                    if kw.arg == "key" and isinstance(kw.value, ast.Lambda):
                        return True
        return False

    def _get_live_sort_key_nodes(tree, keep_defs=False):
        out = []
        for c in _get_live_calls(tree, keep_defs=keep_defs):
            is_sort = (
                (isinstance(c.func, ast.Name) and c.func.id == "sorted")
                or (isinstance(c.func, ast.Attribute) and c.func.attr == "sort")
            )
            if is_sort:
                for kw in c.keywords:
                    if kw.arg == "key":
                        out.append(kw.value)
        return out

    def _has_live_node(tree, node_type, keep_defs=False):
        lt = _prune_dead_tree(tree, keep_defs=keep_defs)
        return any(isinstance(n, node_type) for n in ast.walk(lt))

    def _is_int_list(v):
        return isinstance(v, list) and all(type(x) is int for x in v)

    def _check_demo(pred, var_checks):
        c = _find_demo_cell(pred)
        if c is None:
            return (False, "請先點擊此範例儲存格的 ▶ 播放鍵執行一次！")
        r = _run_cell_sandbox(c["tree"])
        if not r["ok"]:
            return (False, "範例儲存格執行時發生錯誤，請確認未修改範例程式碼後重新執行！")
        for k, fn in var_checks.items():
            if k not in r["env"] or not fn(r["env"][k]):
                return (False, "範例執行結果與預期不符，請勿修改範例變數後重新執行！")
        return (True, "已執行範例儲存格並驗證結果正確！")

    def _find_top_list_var(tree, min_len=1):
        r = _run_cell_sandbox(tree)
        if not r["ok"]:
            return None
        for stmt in tree.body:
            if (
                isinstance(stmt, ast.Assign)
                and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)
            ):
                k = stmt.targets[0].id
                v = r["env"].get(k)
                if isinstance(v, list) and len(v) >= min_len:
                    return k, v
        return None

    def _int_tokens(text):
        return [int(m) for m in re.findall(r"(?<![A-Za-z0-9_.])-?\d+(?![A-Za-z0-9_.])", text)]

    def _has_nested_for(tree):
        lt = _prune_dead_tree(tree)
        for n in ast.walk(lt):
            if isinstance(n, (ast.For, ast.AsyncFor)):
                for child in ast.walk(n):
                    if child is not n and isinstance(child, (ast.For, ast.AsyncFor)):
                        return True
        return False

    def _has_two_pointer_while(tree):
        lt = _prune_dead_tree(tree)
        for n in ast.walk(lt):
            if isinstance(n, ast.While):
                has_inc = False
                has_dec = False
                for sub in ast.walk(n):
                    if isinstance(sub, ast.AugAssign):
                        if isinstance(sub.op, ast.Add):
                            has_inc = True
                        elif isinstance(sub.op, ast.Sub):
                            has_dec = True
                    elif isinstance(sub, ast.Assign):
                        for ch in ast.walk(sub.value):
                            if isinstance(ch, ast.Add):
                                has_inc = True
                            elif isinstance(ch, ast.Sub):
                                has_dec = True
                if has_inc and has_dec:
                    return True
        return False

    def _has_real_lambda_sort(tree, res):
        for sc in res["sorted_calls"]:
            if (
                sc.get("arg0_len", -1) >= 2
                and callable(sc.get("key"))
                and getattr(sc.get("key"), "__name__", "") == "<lambda>"
            ):
                return True
        lt = _prune_dead_tree(tree)
        for c in ast.walk(lt):
            if (
                isinstance(c, ast.Call)
                and isinstance(c.func, ast.Attribute)
                and c.func.attr == "sort"
                and isinstance(c.func.value, ast.Name)
            ):
                obj = res["env"].get(c.func.value.id)
                if isinstance(obj, list) and len(obj) >= 2:
                    for kw in c.keywords:
                        if kw.arg == "key" and isinstance(kw.value, ast.Lambda):
                            return True
        return False

    def _inspect_sort_call(tree, res, var_name=None):
        for sc in res["sorted_calls"]:
            if sc.get("arg0_len", -1) >= 2:
                return {"found": True, "key": sc.get("key"), "reverse": bool(sc.get("reverse", False))}
        lt = _prune_dead_tree(tree)
        for c in ast.walk(lt):
            if (
                isinstance(c, ast.Call)
                and isinstance(c.func, ast.Attribute)
                and c.func.attr == "sort"
                and isinstance(c.func.value, ast.Name)
                and (var_name is None or c.func.value.id == var_name)
            ):
                obj = res["env"].get(c.func.value.id)
                if not isinstance(obj, list) or len(obj) < 2:
                    continue
                k_val = None
                rev_val = False
                for kw in c.keywords:
                    if kw.arg == "key":
                        try:
                            k_val = eval(compile(ast.Expression(kw.value), "<key>", "eval"), res["env"])
                        except Exception:
                            k_val = None
                    elif kw.arg == "reverse":
                        try:
                            rev_val = bool(eval(compile(ast.Expression(kw.value), "<rev>", "eval"), res["env"]))
                        except Exception:
                            rev_val = False
                return {"found": True, "key": k_val, "reverse": rev_val}
        return {"found": False, "key": None, "reverse": False}

    def _has_subseq_positions(text, tokens):
        pos = -1
        for tok in tokens:
            idx = text.find(tok, pos + 1)
            if idx == -1:
                return False
            pos = idx
        return True

    ALL_TAGS = (
        "填空題 12.4.1", "練習題 12.4.1", "挑戰題 12.4.1",
        "填空題 12.4.2", "練習題 12.4.2", "挑戰題 12.4.2",
        "填空題 12.4.3", "練習題 12.4.3", "挑戰題 12.4.3",
        "填空題 12.4.4", "練習題 12.4.4", "挑戰題 12.4.4",
        "填空題 12.4.5", "練習題 12.4.5", "挑戰題 12.4.5",
        "填空題 12.4.6", "練習題 12.4.6", "挑戰題 12.4.6",
    )

    def _chk_1241_fill(g):
        c = _find_work_cell("填空題 12.4.1", lambda x: "srt_wrds" in x["top_names"] and "wrds124" in x["top_names"])
        if c is None:
            return (False, "請完成 12-4-1 填空題（key=lambda x: len(x) * 2）！")
        for ovr, exp in (
            (None, ["c", "go", "python", "javascript"]),
            (["zzzz", "a", "ccc", "bb"], ["a", "bb", "ccc", "zzzz"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"wrds124": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not _has_real_lambda_sort(c["tree"], r):
                return (False, "請對 wrds124 實際使用 key=lambda ... 匿名函數進行排序！")
            kfn = r["sorted_calls"][0]["key"] if r["sorted_calls"] else None
            if not callable(kfn) or kfn("abc") != 6:
                return (False, "lambda 運算應為長度乘以 2（len('abc') * 2 == 6）！")
            if r["env"].get("srt_wrds") != exp:
                return (False, f"排序結果應為 {exp}！")
        return (True, "lambda 乘以 2 長度排序正確！")

    def _chk_1241_prac(g):
        c = _find_work_cell("練習題 12.4.1", lambda x: "ns_dt" in x["top_names"])
        if c is None:
            return (False, "請完成 12-4-1 練習題（ns_dt 依除以 5 的餘數排序）！")
        for ovr, exp, rz in (
            (None, [20, 5, 12, 8, 14, 9], [20, 5]),
            ([10, 11], [10, 11], [10]),
            ([17, 15, 21, 5, 19, 13], [15, 5, 21, 17, 13, 19], [15, 5]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"ns_dt": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not _has_real_lambda_sort(c["tree"], r):
                return (False, "請對 ns_dt 實際使用 sorted/sort 搭配 key=lambda ...！")
            if str(exp) not in r["trimmed"] or str(rz) not in r["lines"][-1]:
                return (False, f"請依序印出餘數排序結果 {exp} 與餘數為 0 者 {rz}！")
        return (True, "模 5 餘數 lambda 排序與篩選全過！")

    def _chk_1241_chal(g):
        c = _find_work_cell("挑戰題 12.4.1", lambda x: "wrds6" in x["top_names"])
        if c is None:
            return (False, "請完成 12-4-1 挑戰題（lambda 大小寫不敏感排序）！")
        for ovr, exp in (
            (None, ["apple", "BANANA", "Cherry", "date"]),
            (["Zebra", "apple", "Banana", "ant"], ["ant", "apple", "Banana", "Zebra"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"wrds6": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _no_trailing_ws(r) or not _has_real_lambda_sort(c["tree"], r):
                return (False, "請對 wrds6 實際使用 lambda 進行大小寫不敏感排序！")
            if str(exp) not in r["trimmed"]:
                return (False, f"預期大小寫不敏感排序結果為 {exp}！")
        return (True, "lambda 大小寫不敏感排序正確！")

    def _chk_1242_fill(g):
        c = _find_work_cell("填空題 12.4.2", lambda x: "srt_sgmn" in x["top_names"] and "segments" in x["top_names"])
        if c is None:
            return (False, "請完成 12-4-2 填空題（key=lambda seg: seg[1] - seg[0]）！")
        for ovr, exp in (
            (None, [[5, 7], [8, 12], [2, 10], [1, 15]]),
            ([[10, 20], [1, 3], [0, 6], [5, 6]], [[5, 6], [1, 3], [0, 6], [10, 20]]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"segments": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not _has_real_lambda_sort(c["tree"], r):
                return (False, "請對 segments 實際使用 lambda 計算線段長度 seg[1] - seg[0]！")
            if r["env"].get("srt_sgmn") != exp:
                return (False, f"依線段長度排序結果應為 {exp}！")
        return (True, "線段長度差值 lambda 排序正確！")

    def _chk_1242_prac(g):
        c = _find_work_cell("練習題 12.4.2", lambda x: "bks" in x["top_names"])
        if c is None:
            return (False, "請完成 12-4-2 練習題（圖書依價格 b[2] 排序）！")
        for ovr, exp in (
            (None, [("APCS 試題", 400, 420), ("Python 入門", 350, 480), ("演算法初階", 280, 550)]),
            ([("A", 100, 200), ("B", 50, 150)], [("B", 50, 150), ("A", 100, 200)]),
            ([("X", 999, 300), ("Y", 10, 500), ("Z", 200, 120)], [("Z", 200, 120), ("X", 999, 300), ("Y", 10, 500)]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"bks": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not _has_real_lambda_sort(c["tree"], r):
                return (False, "請對 bks 實際使用 sorted/sort 搭配 key=lambda ...！")
            if str(exp) not in r["trimmed"] or exp[0][0] not in r["lines"][-1]:
                return (False, f"預期排序 {exp} 與最便宜書名 {exp[0][0]}！")
        return (True, "圖書價格欄位 lambda 排序全過！")

    def _chk_1242_chal(g):
        c = _find_work_cell("挑戰題 12.4.2", lambda x: "packages" in x["top_names"])
        if c is None:
            return (False, "請完成 12-4-2 挑戰題（包裹總體積降序排序）！")
        for ovr, top_pkg, vol, bad_pkgs in (
            (None, "(10, 20, 30)", "6000", ("(5, 5, 50)", "(2, 40, 40)")),
            ([(1, 1, 100), (6, 6, 6), (2, 20, 4), (3, 3, 10)], "(6, 6, 6)", "216", ("(1, 1, 100)", "(3, 3, 10)")),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"packages": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _no_trailing_ws(r) or not _has_real_lambda_sort(c["tree"], r):
                return (False, "請對 packages 實際使用 lambda 進行體積降序排序！")
            out = r["trimmed"]
            if top_pkg not in out or int(vol) not in _int_tokens(out) or any(bp in out for bp in bad_pkgs):
                return (False, f"預期只輸出最大包裹規格 {top_pkg} 與總體積 {vol}！")
        return (True, "包裹總體積降序 lambda 排序正確！")

    def _chk_1243_fill(g):
        c = _find_work_cell("填空題 12.4.3", lambda x: "srt_rstr" in x["top_names"] and "roster" in x["top_names"])
        if c is None:
            return (False, "請完成 12-4-3 填空題（key=lambda s: (s[0], s[1])）！")
        for ovr, exp in (
            (None, [(1, "A", "小華"), (1, "B", "小英"), (2, "A", "小強"), (2, "B", "小明")]),
            ([(2, "C", "甲"), (1, "B", "乙"), (2, "A", "丙"), (1, "A", "丁"), (2, "B", "戊")],
             [(1, "A", "丁"), (1, "B", "乙"), (2, "A", "丙"), (2, "B", "戊"), (2, "C", "甲")]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"roster": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not _has_real_lambda_sort(c["tree"], r):
                return (False, "請對 roster 實際使用 lambda 打包雙鍵元組 (s[0], s[1])！")
            if r["env"].get("srt_rstr") != exp:
                return (False, f"雙準則排序結果應為 {exp}！")
        return (True, "年級與班級雙準則元組排序正確！")

    def _chk_1243_prac(g):
        c = _find_work_cell("練習題 12.4.3", lambda x: "athl_dt" in x["top_names"])
        if c is None:
            return (False, "請完成 12-4-3 練習題（組別升序、秒數升序）！")
        for ovr, exp in (
            (None, [(1, 13.9, "Alice"), (1, 15.2, "Jerry"), (2, 12.8, "Bob"), (2, 14.5, "Tom")]),
            ([(1, 20.0, "A"), (1, 10.0, "B")], [(1, 10.0, "B"), (1, 20.0, "A")]),
            ([(2, 15.0, "X"), (1, 18.0, "Y"), (2, 11.2, "Z"), (1, 12.5, "W")],
             [(1, 12.5, "W"), (1, 18.0, "Y"), (2, 11.2, "Z"), (2, 15.0, "X")]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"athl_dt": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not _has_real_lambda_sort(c["tree"], r):
                return (False, "請對 athl_dt 實際使用 lambda 進行雙升序排序！")
            if str(exp) not in r["trimmed"]:
                return (False, f"雙升序排序結果應為 {exp}！")
        return (True, "選手組別與秒數雙升序排序全過！")

    def _chk_1243_chal(g):
        c = _find_work_cell("挑戰題 12.4.3", lambda x: "bks124" in x["top_names"])
        if c is None:
            return (False, "請完成 12-4-3 挑戰題（年份升序、頁數升序）！")
        for ovr, seq in (
            (None, ["BookD", "BookB", "BookC", "BookA"]),
            ([(2023, 400, "B1"), (2021, 500, "B2"), (2023, 150, "B3"), (2021, 200, "B4")], ["B4", "B2", "B3", "B1"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"bks124": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _no_trailing_ws(r) or not _has_real_lambda_sort(c["tree"], r):
                return (False, "請對 bks124 實際使用 lambda 進行年份與頁數雙升序排序！")
            if not _has_subseq_positions(r["trimmed"], seq):
                return (False, f"輸出順序應為 {seq}（先年份升序、再頁數升序）！")
        return (True, "圖書年份與頁數雙升序排序正確！")

    def _chk_1244_fill(g):
        c = _find_work_cell("填空題 12.4.4", lambda x: "srt_plr" in x["top_names"] and "plr" in x["top_names"])
        if c is None:
            return (False, "請完成 12-4-4 填空題（key=lambda p: (-p[1], p[2])）！")
        for ovr, exp in (
            (None, [("P2", 25, 2), ("P4", 25, 5), ("P3", 20, 1), ("P1", 20, 3)]),
            ([("A", 10, 4), ("B", 30, 5), ("C", 30, 1), ("D", 10, 2)],
             [("C", 30, 1), ("B", 30, 5), ("D", 10, 2), ("A", 10, 4)]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"plr": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not _has_real_lambda_sort(c["tree"], r):
                return (False, "請對 plr 實際使用 lambda 打包 (-p[1], p[2])！")
            if r["env"].get("srt_plr") != exp:
                return (False, f"混合排序結果應為 {exp}（積分降序、犯規升序）！")
        return (True, "積分負號降序與犯規升序混合排序正確！")

    def _chk_1244_prac(g):
        c = _find_work_cell("練習題 12.4.4", lambda x: "employees" in x["top_names"])
        if c is None:
            return (False, "請完成 12-4-4 練習題（績效降序、遲到升序）！")
        for ovr, exp in (
            (None, [(2, 95, 1), (4, 95, 3), (3, 88, 0), (1, 88, 2)]),
            ([(10, 70, 5), (20, 70, 1)], [(20, 70, 1), (10, 70, 5)]),
            ([(1, 80, 3), (2, 95, 4), (3, 95, 1), (4, 80, 0)], [(3, 95, 1), (2, 95, 4), (4, 80, 0), (1, 80, 3)]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"employees": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not _has_real_lambda_sort(c["tree"], r):
                return (False, "請對 employees 實際使用 lambda 進行混合排序！")
            if str(exp) not in r["trimmed"]:
                return (False, f"混合排序結果應為 {exp}！")
        return (True, "員工績效降序與遲到升序全過！")

    def _chk_1244_chal(g):
        c = _find_work_cell("挑戰題 12.4.4", lambda x: "mmbr124" in x["top_names"])
        if c is None:
            return (False, "請完成 12-4-4 挑戰題（等級降序、戰力降序、名稱升序）！")
        for ovr, seq in (
            (None, ["刺客D", "法師B", "弓手C", "勇者A"]),
            ([("勇者Z", 50, 1000), ("勇者A", 50, 1000), ("法師B", 60, 500), ("刺客C", 60, 900), ("弓手D", 50, 2000)],
             ["刺客C", "法師B", "弓手D", "勇者A", "勇者Z"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"mmbr124": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _no_trailing_ws(r) or not _has_real_lambda_sort(c["tree"], r):
                return (False, "請對 mmbr124 實際使用 lambda 打包三重條件 (-m[1], -m[2], m[0])！")
            if not _has_subseq_positions(r["trimmed"], seq):
                return (False, f"三重複合排序順序應為 {seq}！")
        return (True, "公會等級戰力雙降序與名稱升序排序正確！")

    def _chk_1245_fill(g):
        c = _find_work_cell("填空題 12.4.5", lambda x: "srtitms124" in x["top_names"] and "itms124" in x["top_names"])
        if c is None:
            return (False, "請完成 12-4-5 填空題（字典星級與好評雙降序）！")
        for ovr, ids in (
            (None, ["A02", "A03", "A01"]),
            ([{"id": "X1", "rating": 4.5, "reviews": 500},
              {"id": "X2", "rating": 4.9, "reviews": 10},
              {"id": "X3", "rating": 4.9, "reviews": 80},
              {"id": "X4", "rating": 4.5, "reviews": 200}], ["X3", "X2", "X1", "X4"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"itms124": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not _has_real_lambda_sort(c["tree"], r):
                return (False, "請對 itms124 實際使用 lambda 進行雙降序排序！")
            si = r["env"].get("srtitms124")
            if not isinstance(si, list) or [d.get("id") for d in si if isinstance(d, dict)] != ids:
                return (False, f"雙降序排序順序應為 {ids}！")
        return (True, "字典星級與好評雙降序排序正確！")

    def _chk_1245_prac(g):
        c = _find_work_cell("練習題 12.4.5", lambda x: "stu" in x["top_names"])
        if c is None:
            return (False, "請完成 12-4-5 練習題（依 score 降序找榜首）！")
        for ovr, nm, sc, losers in (
            (None, "Bob", "92", ("Amy", "Cindy")),
            ([{"name": "Ken", "score": 60}, {"name": "Leo", "score": 99}], "Leo", "99", ("Ken",)),
            ([{"name": "M", "score": 72}, {"name": "N", "score": 95}, {"name": "P", "score": 88}], "N", "95", ("M", "P")),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"stu": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not _has_real_lambda_sort(c["tree"], r):
                return (False, "請對 stu 實際使用 lambda 依 score 降序排序！")
            out = r["trimmed"]
            if nm not in out or int(sc) not in _int_tokens(out) or any(lo in out for lo in losers):
                return (False, f"預期只輸出榜首姓名 {nm} 與得分 {sc}（請勿印出整份名冊）！")
        return (True, "學生字典 score 降序排序與榜首提取全過！")

    def _chk_1245_chal(g):
        c = _find_work_cell("挑戰題 12.4.5", lambda x: "rstr" in x["top_names"])
        if c is None:
            return (False, "請完成 12-4-5 挑戰題（外送距離與費用雙升序）！")
        for ovr, seq in (
            (None, ["超值便當", "星光漢堡", "經典披薩", "美味炸雞"]),
            ([{"name": "R1", "distance_km": 2.5, "fee": 50},
              {"name": "R2", "distance_km": 1.0, "fee": 30},
              {"name": "R3", "distance_km": 2.5, "fee": 15},
              {"name": "R4", "distance_km": 1.0, "fee": 10}], ["R4", "R2", "R3", "R1"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"rstr": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _no_trailing_ws(r) or not _has_real_lambda_sort(c["tree"], r):
                return (False, "請對 rstr 實際使用 lambda 進行距離與費用雙升序排序！")
            if not _has_subseq_positions(r["trimmed"], seq):
                return (False, f"外送推薦順序應為 {seq}（先距離升序、再費用升序）！")
        return (True, "餐廳外送距離與費用雙升序排序正確！")

    def _chk_1246_fill(g):
        c = _find_work_cell("填空題 12.4.6", lambda x: "frth_sttn" in x["top_names"] and "stations" in x["top_names"])
        if c is None:
            return (False, "請完成 12-4-6 填空題（距離平方降序 reverse=True）！")
        for ovr, exp in (
            (None, [(30, 0), (10, 20), (15, 15), (5, 5)]),
            ([(3, 4), (10, 0), (1, 1), (6, 8)], [(10, 0), (6, 8), (3, 4), (1, 1)]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"stations": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not _has_real_lambda_sort(c["tree"], r) or not r["sorted_calls"]:
                return (False, "請對 stations 實際使用 lambda 計算距離平方並指定 reverse=True！")
            if r["sorted_calls"][0]["reverse"] is not True or r["env"].get("frth_sttn") != exp:
                return (False, f"基地台由遠到近降序結果應為 {exp}！")
        return (True, "基地台距離平方降序排序正確！")

    def _chk_1246_prac(g):
        c = _find_work_cell("練習題 12.4.6", lambda x: "pt124" in x["top_names"])
        if c is None:
            return (False, "請完成 12-4-6 練習題（距離平方升序與最近點）！")
        for ovr, exp, d2 in (
            (None, [(-1, -1), (1, 2), (0, 3), (4, 3)], "2"),
            ([(10, 0), (0, 1)], [(0, 1), (10, 0)], "1"),
            ([(-5, 0), (2, 2), (0, -1), (3, 4)], [(0, -1), (2, 2), (-5, 0), (3, 4)], "1"),
            ([(5, 0), (3, 3)], [(3, 3), (5, 0)], "18"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"pt124": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not _has_real_lambda_sort(c["tree"], r):
                return (False, "請對 pt124 實際使用 lambda 計算距離平方排序！")
            if str(exp) not in r["trimmed"] or int(d2) not in _int_tokens(r["lines"][-1]):
                return (False, f"預期歐幾里得距離平方排序 {exp} 與最近距離平方 {d2}（請勿誤用曼哈頓距離）！")
        return (True, "座標距離平方升序與最近點定位全過！")

    def _chk_1246_chal(g):
        c = _find_work_cell("挑戰題 12.4.6", lambda x: "chests" in x["top_names"])
        if c is None:
            return (False, "請完成 12-4-6 挑戰題（相對於玩家 (1, 2) 距離平方排序）！")
        for ovr, seq in (
            (None, ["(7, 7)", "(9, 0)", "(5, 12)", "(0, -10)", "(-6, -8)"]),
            ([(6, 2), (4, 5), (1, 3), (10, 10)], ["(1, 3)", "(4, 5)", "(6, 2)", "(10, 10)"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"chests": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _no_trailing_ws(r) or not _has_real_lambda_sort(c["tree"], r):
                return (False, "請對 chests 實際使用 lambda 計算相對距離平方排序（不可用 {tuple:<9} 格式化）！")
            sc = r["env"].get("srt_chst")
            if isinstance(sc, list) and [str(x) for x in sc] == seq:
                continue
            if not _has_subseq_positions(r["trimmed"], seq):
                return (False, f"寶箱依離 (1, 2) 距離平方由近到遠順序應為 {seq}！")
        return (True, "寶箱相對距離平方尋寶排序正確！")

    test_cases = [
        ("12-4-1", "範例題", "執行範例：lambda 匿名函數語法對照", 5, ("demo_dst10",),
         lambda g: _check_demo(lambda x: "demo_dst10" in x["top_names"], {"demo_dst10": lambda v: v == [9, 15, 4, 2, 28, 31]})),
        ("12-4-1", "填空題", "lambda 乘以 2 長度排序", 5, ("srt_wrds",), _chk_1241_fill),
        ("12-4-1", "練習題", "模 5 餘數 lambda 排序與篩選", 5, ("ns_dt",), _chk_1241_prac),
        ("12-4-1", "挑戰題", "lambda 大小寫不敏感排序", 5, ("wrds6",), _chk_1241_chal),

        ("12-4-2", "範例題", "執行範例：多元組依特定欄位排序", 4, ("demo_mdsc",),
         lambda g: _check_demo(lambda x: "demo_mdsc" in x["top_names"], {"demo_mdsc": lambda v: v[0][0] == "小美"})),
        ("12-4-2", "填空題", "線段長度差值 lambda 排序", 4, ("srt_sgmn",), _chk_1242_fill),
        ("12-4-2", "練習題", "圖書價格欄位 lambda 排序", 4, ("bks",), _chk_1242_prac),
        ("12-4-2", "挑戰題", "包裹總體積降序 lambda 排序", 4, ("packages",), _chk_1242_chal),

        ("12-4-3", "範例題", "執行範例：元組打包雙鍵值升序排序", 4, ("demo_srtxy",),
         lambda g: _check_demo(lambda x: "demo_srtxy" in x["top_names"], {"demo_srtxy": lambda v: v == [(1, 3), (1, 8), (2, 4), (3, 2), (3, 5), (3, 7)]})),
        ("12-4-3", "填空題", "年級與班級雙準則元組排序", 4, ("srt_rstr",), _chk_1243_fill),
        ("12-4-3", "練習題", "選手組別與秒數雙升序排序", 4, ("athl_dt",), _chk_1243_prac),
        ("12-4-3", "挑戰題", "圖書年份與頁數雙升序排序", 4, ("bks124",), _chk_1243_chal),

        ("12-4-4", "範例題", "執行範例：成績降序學號升序混合排序", 4, ("demo_rmix",),
         lambda g: _check_demo(lambda x: "demo_rmix" in x["top_names"], {"demo_rmix": lambda v: v[0][0] == 101 and v[1][0] == 104})),
        ("12-4-4", "填空題", "積分負號降序與犯規升序", 4, ("srt_plr",), _chk_1244_fill),
        ("12-4-4", "練習題", "員工績效降序與遲到升序", 4, ("employees",), _chk_1244_prac),
        ("12-4-4", "挑戰題", "公會等級戰力雙降序與名稱升序", 4, ("mmbr124",), _chk_1244_chal),

        ("12-4-5", "範例題", "執行範例：字典串列依價格升序排序", 4, ("demo_prc",),
         lambda g: _check_demo(lambda x: "demo_prc" in x["top_names"], {"demo_prc": lambda v: v[0]["name"] == "霜淇淋"})),
        ("12-4-5", "填空題", "字典星級評分與好評數雙降序", 4, ("srtitms124",), _chk_1245_fill),
        ("12-4-5", "練習題", "學生字典分數降序與榜首提取", 4, ("stu",), _chk_1245_prac),
        ("12-4-5", "挑戰題", "餐廳外送距離與費用雙升序", 4, ("rstr",), _chk_1245_chal),

        ("12-4-6", "範例題", "執行範例：座標離原點距離平方排序", 4, ("demo_sdst",),
         lambda g: _check_demo(lambda x: "demo_sdst" in x["top_names"], {"demo_sdst": lambda v: v[0] == (1, 1)})),
        ("12-4-6", "填空題", "基地台原點距離平方降序", 4, ("frth_sttn",), _chk_1246_fill),
        ("12-4-6", "練習題", "二維座標距離平方升序與最近點", 4, ("pt124",), _chk_1246_prac),
        ("12-4-6", "挑戰題", "寶箱相對於玩家 (1, 2) 距離平方排序", 4, ("chests",), _chk_1246_chal),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底駕馭 lambda 與多鍵複合排序，考場多條件題迎刃而解！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 匿名函數與元組打包技巧純熟，稍微檢查次鍵方向即可滿分！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基本 lambda 排序已上手，請留意混合升降序負號技巧！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 12-4：匿名函數 lambda 與多準則複合鍵值排序 —— 自動評分報告")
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
        "unit": "12-4",
        "unit_title": "匿名函數 lambda 與多準則複合鍵值排序",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_12_4.py",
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
auto_grade_unit_12_4()

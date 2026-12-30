# ==============================================================================
# 🧪 《PythAPCS123》單元 12-3：自訂排序鍵值基礎：key 參數與具名函數（Named Functions） —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_12_3.py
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
NOTEBOOK_FILE = "PythAPCS123_12-3_numeric_types_int_and_float.ipynb"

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


def auto_grade_unit_12_3(env=None):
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
        "填空題 12.3.1", "練習題 12.3.1", "挑戰題 12.3.1",
        "填空題 12.3.2", "練習題 12.3.2", "挑戰題 12.3.2",
        "填空題 12.3.3", "練習題 12.3.3", "挑戰題 12.3.3",
        "填空題 12.3.4", "練習題 12.3.4", "挑戰題 12.3.4",
        "填空題 12.3.5", "練習題 12.3.5", "挑戰題 12.3.5",
        "填空題 12.3.6", "練習題 12.3.6", "挑戰題 12.3.6",
    )

    def _chk_1231_fill(g):
        c = _find_work_cell("填空題 12.3.1", lambda x: "srt_slgn" in x["top_names"] and "word_len" in x["top_names"])
        if c is None:
            return (False, "請完成 12-3-1 填空題（定義 word_len 並傳入 key=word_len）！")
        for ovr, exp in (
            (None, ["Hi", "Go!", "Never give up", "Keep learning python"]),
            (["abcd", "x", "ab", "abcdef"], ["x", "ab", "abcd", "abcdef"]),
            (["bb", "aa", "c"], ["c", "bb", "aa"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"slogans": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "執行異常或未呼叫 sorted()！")
            wl = r["env"].get("word_len")
            if not callable(wl) or wl("hello") != 5 or r["sorted_calls"][0]["key"] is not wl:
                return (False, "請定義 word_len(s) 回傳 len(s) 並傳入 key=word_len！")
            if r["env"].get("srt_slgn") != exp:
                return (False, f"依長度穩定排序結果應為 {exp}！")
        return (True, "word_len 與 key=word_len 長度投射排序正確！")

    def _chk_1231_prac(g):
        c = _find_work_cell("練習題 12.3.1", lambda x: "phrases" in x["top_names"])
        if c is None:
            return (False, "請完成 12-3-1 練習題（定義 text_length 並依長度排序 phrases）！")
        for ovr, exp in (
            (None, ["pie", "fig", "apple", "banana", "watermelon"]),
            (["code", "c", "python"], ["c", "code", "python"]),
            (["zz", "aaaa", "b", "ccc"], ["b", "zz", "ccc", "aaaa"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"phrases": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "執行異常或未呼叫 sorted()！")
            tl = r["env"].get("text_length")
            if not callable(tl) or tl("apcs") != 4 or r["sorted_calls"][0]["key"] is not tl:
                return (False, "請定義 text_length(text) 回傳 len(text) 並傳入 key=text_length！")
            if str(exp) not in r["trimmed"] or exp[-1] not in r["lines"][-1]:
                return (False, f"預期排序 {exp} 與最長字串 {exp[-1]}！")
        return (True, "text_length 特徵排序與最長字串標註全過！")

    def _chk_1231_chal(g):
        c = _find_work_cell("挑戰題 12.3.1", lambda x: "titles" in x["top_names"])
        if c is None:
            return (False, "請完成 12-3-1 挑戰題（具名長度函數搭配 reverse=True）！")
        if not _has_live_node(c["tree"], ast.FunctionDef, keep_defs=True):
            return (False, "請定義一個取得字串長度的具名函數！")
        for ovr, exp in (
            (None, ["AI Revolution in Modern World", "How to Code", "Python", "APCS"]),
            (["Hi", "Medium Title", "A", "Longest Title Here!!"], ["Longest Title Here!!", "Medium Title", "Hi", "A"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"titles": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _no_trailing_ws(r):
                return (False, "執行異常或輸出含行末空白！")
            si = _inspect_sort_call(c["tree"], r, "titles")
            if not si["found"] or not callable(si["key"]) or si["reverse"] is not True or si["key"]("abcd") != 4:
                return (False, "請傳入長度函數作為 key= 並加上 reverse=True！")
            if not _has_subseq_positions(r["trimmed"], exp):
                return (False, f"輸出順序應為由長到短：{exp}！")
        return (True, "文章標題依長度降序排列正確！")

    def _chk_1232_fill(g):
        c = _find_work_cell("填空題 12.3.2", lambda x: "srt_dvtn" in x["top_names"] and "srt_tgs123" in x["top_names"])
        if c is None:
            return (False, "請完成 12-3-2 填空題（key=abs 與 key=len, reverse=True）！")
        for ovr, e1, e2 in (
            (None, [-1, 3, -4, 12, 18, -25], ["programming", "algorithm", "python", "ai", "it"]),
            ({"deviations": [-10, 2, -5, 1, 7], "tgs": ["x", "abcd", "yz", "abcdef"]}, [1, 2, -5, 7, -10], ["abcdef", "abcd", "yz", "x"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or len(r["sorted_calls"]) < 2:
                return (False, "請使用 key=abs 與 key=len（不加括號）！")
            keys = [sc["key"] for sc in r["sorted_calls"]]
            if abs not in keys or len not in keys:
                return (False, "必須直接傳入內建函數名牌 abs 與 len（不加括號）！")
            if r["env"].get("srt_dvtn") != e1 or r["env"].get("srt_tgs123") != e2:
                return (False, "排序結果不符預期（請確認第二題有設定 reverse=True）！")
        return (True, "內建 key=abs 與 key=len 排序完全正確！")

    def _chk_1232_prac(g):
        c = _find_work_cell("練習題 12.3.2", lambda x: "errors" in x["top_names"])
        if c is None:
            return (False, "請完成 12-3-2 練習題（errors.sort(key=abs) 原地排序）！")
        if _has_sort_assign_trap(c["tree"], "errors") or not _has_live_method_call(c["tree"], "errors", "sort"):
            return (False, "請單獨呼叫 errors.sort(key=abs) 原地排序！")
        for ovr, exp in (
            (None, [-0.1, 0.2, 0.5, -0.8, 1.2, -1.5]),
            ([5, -2, 1], [1, -2, 5]),
            ([-3.0, 0.4, -0.2, 1.5], [-0.2, 0.4, 1.5, -3.0]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"errors": ovr} if ovr is not None else None))
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if r["env"].get("errors") != exp or str(exp) not in r["trimmed"]:
                return (False, f"errors 排序結果應為 {exp}！")
            if ovr is not None and r["env"].get("errors") is not r["override_refs"]["errors"]:
                return (False, "errors 必須原地修改（不可用 sorted 覆蓋）！")
        return (True, "errors.sort(key=abs) 原地絕對值排序全過！")

    def _chk_1232_chal(g):
        c = _find_work_cell("挑戰題 12.3.2", lambda x: "passwords" in x["top_names"])
        if c is None:
            return (False, "請完成 12-3-2 挑戰題（key=len 找最短與最長密碼）！")
        for ovr, mn, mx, diff in (
            (None, "a", "super_secret_master_key_2026", "27"),
            (["abc", "1234567890", "xy", "hello"], "xy", "1234567890", "8"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"passwords": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _no_trailing_ws(r) or not r["sorted_calls"]:
                return (False, "請使用 sorted(passwords, key=len)！")
            if r["sorted_calls"][0]["key"] is not len:
                return (False, "必須傳入 key=len！")
            out = r["trimmed"]
            if mn not in out or mx not in out or int(diff) not in _int_tokens(out):
                return (False, f"預期最短 {mn!r}、最長 {mx!r}、長度差 {diff}！")
        return (True, "使用 key=len 定位極值密碼與計算字數差正確！")

    def _chk_1233_fill(g):
        c = _find_work_cell("填空題 12.3.3", lambda x: "vwl_ordr" in x["top_names"] and "count_vowels" in x["top_names"])
        if c is None:
            return (False, "請完成 12-3-3 填空題（count_vowels 並傳入 key=count_vowels）！")
        for ovr, exp in (
            (None, ["sky", "python", "tea", "queue", "beautiful"]),
            (["aeiou", "dry", "cat", "area"], ["dry", "cat", "area", "aeiou"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"wrds123": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "執行異常或未呼叫 sorted()！")
            cv = r["env"].get("count_vowels")
            if not callable(cv) or cv("AEIOU") != 5 or cv("rhythm") != 0 or r["sorted_calls"][0]["key"] is not cv:
                return (False, "count_vowels 須正確回傳母音次數並作為 key=count_vowels！")
            if r["env"].get("vwl_ordr") != exp:
                return (False, f"vwl_ordr 排序結果應為 {exp}！")
        return (True, "count_vowels 與母音數量排序完全正確！")

    def _chk_1233_prac(g):
        c = _find_work_cell("練習題 12.3.3", lambda x: "raw_vls" in x["top_names"])
        if c is None:
            return (False, "請完成 12-3-3 練習題（distance_from_50 排序 raw_vls）！")
        for ovr, exp in (
            (None, [48, 53, 42, 65, 20, 80]),
            ([10, 90, 50], [50, 10, 90]),
            ([100, 47, 52, 30], [52, 47, 30, 100]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"raw_vls": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "執行異常或未呼叫 sorted()！")
            df50 = r["env"].get("distance_from_50")
            if not callable(df50) or df50(42) != 8 or df50(53) != 3 or r["sorted_calls"][0]["key"] is not df50:
                return (False, "請定義 distance_from_50(x) 回傳 abs(x - 50) 並傳入 key=！")
            if str(exp) not in r["trimmed"] or str(exp[0]) not in r["lines"][-1]:
                return (False, f"預期排序 {exp} 與最接近 50 的數值 {exp[0]}！")
        return (True, "distance_from_50 距離排序全過！")

    def _chk_1233_chal(g):
        c = _find_work_cell("挑戰題 12.3.3", lambda x: "ns123" in x["top_names"])
        if c is None:
            return (False, "請完成 12-3-3 挑戰題（calc_digit_sum 數位和排序）！")
        for ovr, exp in (
            (None, [11, 123, 204, 45, 90]),
            ([89, 100, 55, 21], [100, 21, 55, 89]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"ns123": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _no_trailing_ws(r):
                return (False, "執行異常或輸出含行末空白！")
            si = _inspect_sort_call(c["tree"], r, "ns123")
            fn = r["env"].get("calc_digit_sum")
            if not callable(fn) or fn(123) != 6 or fn(1000) != 1 or not si["found"] or si["key"] is not fn:
                return (False, "請定義 calc_digit_sum(num) 回傳各位數之和並傳入 key=！")
            if str(exp) not in r["trimmed"]:
                return (False, f"預期數位和升序結果為 {exp}！")
        return (True, "calc_digit_sum 各位數和升序排序正確！")

    def _chk_1234_fill(g):
        c = _find_work_cell("填空題 12.3.4", lambda x: "srt_y" in x["top_names"] and "get_y" in x["top_names"])
        if c is None:
            return (False, "請完成 12-3-4 填空題（get_y 回傳 pt[1] 並傳入 key=get_y）！")
        for ovr, exp in (
            (None, [(3, 1), (2, 4), (10, 5), (8, 9)]),
            ([(1, 9), (9, 2), (5, 2), (0, 6)], [(9, 2), (5, 2), (0, 6), (1, 9)]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"pt123": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "執行異常或未呼叫 sorted()！")
            gy = r["env"].get("get_y")
            if not callable(gy) or gy((10, 5)) != 5 or r["sorted_calls"][0]["key"] is not gy:
                return (False, "請定義 get_y(pt) 回傳 pt[1] 並傳入 key=get_y！")
            if r["env"].get("srt_y") != exp:
                return (False, f"依 Y 軸穩定排序結果應為 {exp}！")
        return (True, "get_y 與元組第二欄位排序正確！")

    def _chk_1234_prac(g):
        c = _find_work_cell("練習題 12.3.4", lambda x: "rcrd" in x["top_names"])
        if c is None:
            return (False, "請完成 12-3-4 練習題（get_seniority 降序排序）！")
        for ovr, exp in (
            (None, [("E02", 12), ("E03", 7), ("E01", 3), ("E04", 1)]),
            ([("A", 5), ("B", 10)], [("B", 10), ("A", 5)]),
            ([("K1", 2), ("K2", 15), ("K3", 8)], [("K2", 15), ("K3", 8), ("K1", 2)]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"rcrd": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            si = _inspect_sort_call(c["tree"], r, "rcrd")
            gs = r["env"].get("get_seniority")
            if not callable(gs) or gs(("X", 7)) != 7 or not si["found"] or si["key"] is not gs or si["reverse"] is not True:
                return (False, "請定義 get_seniority(rec) 並搭配 key=get_seniority, reverse=True！")
            if str(exp) not in r["trimmed"] or exp[0][0] not in r["lines"][-1]:
                return (False, f"預期排序 {exp} 與最資深員工 {exp[0][0]}！")
        return (True, "get_seniority 員工年資降序排序全過！")

    def _chk_1234_chal(g):
        c = _find_work_cell("挑戰題 12.3.4", lambda x: "invn123" in x["top_names"])
        if c is None:
            return (False, "請完成 12-3-4 挑戰題（get_total_value 庫存總資產降序）！")
        for ovr, exp_names in (
            (None, ["櫻桃", "香蕉", "芭樂", "蘋果"]),
            ([("A", 100, 2), ("B", 15, 50), ("C", 40, 10)], ["B", "C", "A"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"invn123": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _no_trailing_ws(r):
                return (False, "執行異常或輸出含行末空白！")
            si = _inspect_sort_call(c["tree"], r, "invn123")
            gtv = r["env"].get("get_total_value")
            if not callable(gtv) or gtv(("Z", 20, 5)) != 100 or not si["found"] or si["key"] is not gtv or si["reverse"] is not True:
                return (False, "請定義 get_total_value(item) 回傳單價*數量並降序排序！")
            if not _has_subseq_positions(r["trimmed"], exp_names):
                return (False, f"輸出順序應為 {exp_names}！")
        return (True, "get_total_value 庫存總價值降序排序正確！")

    def _chk_1235_fill(g):
        c = _find_work_cell("填空題 12.3.5", lambda x: "srtitms123" in x["top_names"] and "get_price" in x["top_names"])
        if c is None:
            return (False, "請完成 12-3-5 填空題（get_price 排序 crt123.items()）！")
        for ovr, exp in (
            (None, [("Eraser", 20), ("Pen", 45), ("Book", 350), ("Headphones", 1200)]),
            ({"Z": 500, "A": 100, "M": 300}, [("A", 100), ("M", 300), ("Z", 500)]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"crt123": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "執行異常或未呼叫 sorted()！")
            gp = r["env"].get("get_price")
            if not callable(gp) or gp(("X", 99)) != 99 or r["sorted_calls"][0]["key"] is not gp:
                return (False, "請定義 get_price 回傳 item_pair[1] 並傳入 key=get_price！")
            if r["env"].get("srtitms123") != exp:
                return (False, f"依價格升序結果應為 {exp}！")
        return (True, "crt123.items() 依價格升序排序正確！")

    def _chk_1235_prac(g):
        c = _find_work_cell("練習題 12.3.5", lambda x: "frq" in x["top_names"])
        if c is None:
            return (False, "請完成 12-3-5 練習題（get_frequency 降序排序 frq.items()）！")
        for ovr, exp in (
            (None, [("the", 42), ("is", 30), ("python", 15), ("code", 8)]),
            ({"cat": 5, "dog": 10}, [("dog", 10), ("cat", 5)]),
            ({"a": 3, "b": 25, "c": 12}, [("b", 25), ("c", 12), ("a", 3)]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"frq": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "執行異常或未呼叫 sorted()！")
            gf = r["env"].get("get_frequency")
            if not callable(gf) or gf(("k", 12)) != 12 or r["sorted_calls"][0]["key"] is not gf or r["sorted_calls"][0]["reverse"] is not True:
                return (False, "請定義 get_frequency 並搭配 key=get_frequency, reverse=True！")
            if str(exp) not in r["trimmed"] or exp[0][0] not in r["lines"][-1]:
                return (False, f"預期詞頻排行 {exp} 與最高頻單字 {exp[0][0]}！")
        return (True, "frq.items() 詞頻降序排行全過！")

    def _chk_1235_chal(g):
        c = _find_work_cell("挑戰題 12.3.5", lambda x: "customers" in x["top_names"])
        if c is None:
            return (False, "請完成 12-3-5 挑戰題（VIP 前兩大消費合計與佔比）！")
        for ovr, s_exp, ratio_exp in (
            (None, "13800", "70.1"),
            ({"U1": 100, "U2": 600, "U3": 300, "U4": 1000}, "1600", "80.0"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"customers": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _no_trailing_ws(r) or not r["sorted_calls"]:
                return (False, "執行異常或未呼叫 sorted()！")
            out = r["trimmed"]
            if int(s_exp) not in _int_tokens(out) or ratio_exp not in out:
                return (False, f"預期前兩大合計 {s_exp} 與佔比 {ratio_exp}%！")
        return (True, "VIP 消費排序與營業額佔比計算正確！")

    def _chk_1236_fill(g):
        c = _find_work_cell("填空題 12.3.6", lambda x: "sf_srt" in x["top_names"] and "safe_second_char" in x["top_names"])
        if c is None:
            return (False, "請完成 12-3-6 填空題（修復 safe_second_char 邊界防禦）！")
        for ovr, exp in (
            (None, ["a", "", "cat", "banana", "dog"]),
            (["dz", "a", "", "ca", "bm"], ["a", "", "ca", "bm", "dz"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"wrds4": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "執行異常或未呼叫 sorted()！")
            ssc = r["env"].get("safe_second_char")
            if not callable(ssc) or ssc("") != "" or ssc("x") != "" or ssc("dog") != "o" or r["sorted_calls"][0]["key"] is not ssc:
                return (False, "safe_second_char 須在長度 <2 時回傳空字串 ''，否則回傳 s[1]！")
            if r["env"].get("sf_srt") != exp:
                return (False, f"安全排序結果應為 {exp}！")
        return (True, "safe_second_char 防禦修復與安全排序正確！")

    def _chk_1236_prac(g):
        c = _find_work_cell("練習題 12.3.6", lambda x: "dates" in x["top_names"])
        if c is None:
            return (False, "請完成 12-3-6 練習題（get_month 單獨驗證與 dates 排序）！")
        for ovr, exp in (
            (None, ["2026-01-30", "2026-03-21", "2026-08-14", "2026-11-05"]),
            (["2025-12-01", "2025-02-28"], ["2025-02-28", "2025-12-01"]),
            (["2026-10-05", "2026-02-19", "2026-07-01"], ["2026-02-19", "2026-07-01", "2026-10-05"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"dates": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "執行異常或未呼叫 sorted()！")
            gm = r["env"].get("get_month")
            if not callable(gm) or gm("2026-09-15") != 9 or type(gm("2026-09-15")) is not int or r["sorted_calls"][0]["key"] is not gm:
                return (False, "get_month 須回傳月份整數 int（例如 9）並傳入 key=get_month！")
            if 9 not in _int_tokens(r["lines"][0]) or str(exp) not in r["trimmed"]:
                return (False, "請先單獨印出 2026-09-15 的月份 9，再印出排序後的 dates！")
        return (True, "get_month 單獨驗證與 dates 排序全過！")

    def _chk_1236_chal(g):
        c = _find_work_cell("挑戰題 12.3.6", lambda x: "racer_data" in x["top_names"])
        if c is None:
            return (False, "請完成 12-3-6 挑戰題（time_to_seconds 單獨驗證與賽車冠軍）！")
        for ovr, champ, losers in (
            (None, "Mario", ("Peach", "Bowser", "Toad")),
            ([("A", "10:05"), ("B", "2:30"), ("C", "1:59")], "C", ("A", "B")),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"racer_data": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _no_trailing_ws(r):
                return (False, "執行異常或輸出含行末空白！")
            si = _inspect_sort_call(c["tree"], r, "racer_data")
            tts = r["env"].get("time_to_seconds")
            if not callable(tts) or tts(("Luigi", "2:05")) != 125 or type(tts(("X", "10:09"))) is not int or tts(("X", "10:09")) != 609:
                return (False, "time_to_seconds 必須回傳總秒數 int（分*60 + 秒），切勿比對字串字典序！")
            if not si["found"] or si["key"] is not tts:
                return (False, "必須將 time_to_seconds 傳入 key= 排序！")
            last_ln = r["lines"][-1]
            if 125 not in _int_tokens(r["trimmed"]) or champ not in last_ln or any(lo in last_ln for lo in losers):
                return (False, f"請先印出 125 秒單獨驗證，並在最後一行僅輸出冠軍 {champ}！")
        return (True, "time_to_seconds 轉秒數驗證與冠軍定位正確！")

    test_cases = [
        ("12-3-1", "範例題", "執行範例：key 參數特徵投射原理", 5, ("demo_l123",),
         lambda g: _check_demo(lambda x: "demo_l123" in x["top_names"], {"demo_l123": lambda v: v == ["ox", "cat", "dog", "elephant", "hippopotamus"]})),
        ("12-3-1", "填空題", "定義 word_len 並以 key=word_len 排序", 5, ("srt_slgn",), _chk_1231_fill),
        ("12-3-1", "練習題", "text_length 依長度升序排序 phrases", 5, ("phrases",), _chk_1231_prac),
        ("12-3-1", "挑戰題", "長度函數搭配 reverse=True 標題排序", 5, ("titles",), _chk_1231_chal),

        ("12-3-2", "範例題", "執行範例：內建 key=abs 與 key=len", 4, ("demo_abs", "demo_len0"),
         lambda g: _check_demo(lambda x: "demo_abs" in x["top_names"], {"demo_abs": lambda v: v == [-1, -2, 3, 8, 10, -15]})),
        ("12-3-2", "填空題", "內建 key=abs 與 key=len 不加括號", 4, ("srt_dvtn", "srt_tgs123"), _chk_1232_fill),
        ("12-3-2", "練習題", "errors.sort(key=abs) 原地絕對值排序", 4, ("errors",), _chk_1232_prac),
        ("12-3-2", "挑戰題", "key=len 定位最短與最長密碼", 4, ("passwords",), _chk_1232_chal),

        ("12-3-3", "範例題", "執行範例：自訂具名函數依個位數排序", 4, ("demo_ldsrt",),
         lambda g: _check_demo(lambda x: "demo_ldsrt" in x["top_names"], {"demo_ldsrt": lambda v: v == [31, 142, 64, 85, 79]})),
        ("12-3-3", "填空題", "count_vowels 依母音數排序單字", 4, ("vwl_ordr",), _chk_1233_fill),
        ("12-3-3", "練習題", "distance_from_50 距離排序 raw_vls", 4, ("raw_vls",), _chk_1233_prac),
        ("12-3-3", "挑戰題", "calc_digit_sum 各位數和升序排序", 4, ("ns123",), _chk_1233_chal),

        ("12-3-4", "範例題", "執行範例：多元組依第二欄位成績排序", 4, ("demo_rdsc",),
         lambda g: _check_demo(lambda x: "demo_rdsc" in x["top_names"], {"demo_rdsc": lambda v: v[0] == ("David", 99)})),
        ("12-3-4", "填空題", "get_y 依 Y 軸座標升序排序 pt123", 4, ("srt_y",), _chk_1234_fill),
        ("12-3-4", "練習題", "get_seniority 依年資降序排序 rcrd", 4, ("rcrd",), _chk_1234_prac),
        ("12-3-4", "挑戰題", "get_total_value 庫存總資產降序排序", 4, ("invn123",), _chk_1234_chal),

        ("12-3-5", "範例題", "執行範例：依字典 Value 排序投票排行", 4, ("demo_routs",),
         lambda g: _check_demo(lambda x: "demo_routs" in x["top_names"], {"demo_routs": lambda v: v[0] == ("Charlie", 24)})),
        ("12-3-5", "填空題", "get_price 排序 crt123.items()", 4, ("srtitms123",), _chk_1235_fill),
        ("12-3-5", "練習題", "get_frequency 詞頻降序排行", 4, ("frq",), _chk_1235_prac),
        ("12-3-5", "挑戰題", "VIP 顧客前兩大消費合計與佔比", 4, ("customers",), _chk_1235_chal),

        ("12-3-6", "範例題", "執行範例：具名 key 函數單獨除錯驗證", 4, ("demo_sext", "demo_sfls"),
         lambda g: _check_demo(lambda x: "demo_sfls" in x["top_names"], {"demo_sext": lambda v: v == "png"})),
        ("12-3-6", "填空題", "safe_second_char 邊界防禦與安全排序", 4, ("sf_srt",), _chk_1236_fill),
        ("12-3-6", "練習題", "get_month 單獨驗證並排序 dates", 4, ("dates",), _chk_1236_prac),
        ("12-3-6", "挑戰題", "time_to_seconds 單獨驗證與賽車冠軍", 4, ("racer_data",), _chk_1236_chal),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 精通自訂鍵值與特徵投射，具備單獨除錯 key 函數的頂級素養！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 具名函數排序與字典走訪掌握極佳，細心檢查即可滿分！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 已建立 key 參數觀念，請牢記傳函數名牌不加括號的鐵律！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 12-3：自訂排序鍵值基礎：key 參數與具名函數（Named Functions） —— 自動評分報告")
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
        "unit": "12-3",
        "unit_title": "自訂排序鍵值基礎：key 參數與具名函數（Named Functions）",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_12_3.py",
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
auto_grade_unit_12_3()

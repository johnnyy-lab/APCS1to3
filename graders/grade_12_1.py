# ==============================================================================
# 🧪 《PythAPCS123》單元 12-1：就地排序（sort）與新物件排序（sorted） —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_12_1.py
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
NOTEBOOK_FILE = "PythAPCS123_12-1_numeric_types_int_and_float.ipynb"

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


def auto_grade_unit_12_1(env=None):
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
        "填空題 12.1.1", "練習題 12.1.1", "挑戰題 12.1.1",
        "填空題 12.1.2", "練習題 12.1.2", "挑戰題 12.1.2",
        "填空題 12.1.3", "練習題 12.1.3", "挑戰題 12.1.3",
        "填空題 12.1.4", "練習題 12.1.4", "挑戰題 12.1.4",
        "填空題 12.1.5", "練習題 12.1.5", "挑戰題 12.1.5",
        "填空題 12.1.6", "練習題 12.1.6", "挑戰題 12.1.6",
    )

    def _chk_1211_fill(g):
        c = _find_work_cell("填空題 12.1.1", lambda x: "srt_hght" in x["top_names"] and "heights" in x["top_names"])
        if c is None:
            return (False, "請完成 12-1-1 填空題（填入 sorted 與 -1）並執行該儲存格！")
        r0 = _run_cell_sandbox(c["tree"], spy_sorted=True)
        if not r0["ok"] or not r0["sorted_calls"] or r0["env"].get("srt_hght") != [158, 165, 169, 172, 175, 180]:
            return (False, "預設測資 srt_hght 應使用 sorted(heights) 取得 [158, 165, 169, 172, 175, 180]！")
        if not _is_clean_output(r0) or "180" not in r0["lines"][-1]:
            return (False, "最後一行請印出最高身高 180，且注意不要有多餘空行或行末空白！")
        r1 = _run_cell_sandbox(c["tree"], overrides={"heights": [190, 152, 177, 161]}, spy_sorted=True)
        if not r1["ok"] or "heights" not in r1["applied"] or r1["env"].get("srt_hght") != [152, 161, 177, 190]:
            return (False, "動態測資驗證失敗：請勿硬寫排序結果，務必使用 sorted(heights)！")
        if not r1["lines"] or "190" not in r1["lines"][-1] or "180" in r1["lines"][-1]:
            return (False, "請以索引 [-1] 動態取得最高身高，切勿寫死 [5] 或 180！")
        return (True, "sorted() 升序排序與最高身高索引 [-1] 正確！")

    def _chk_1211_prac(g):
        c = _find_work_cell("練習題 12.1.1", lambda x: "raw_data" in x["top_names"])
        if c is None:
            return (False, "請完成 12-1-1 練習題（raw_data 升序排序與全距）並執行該儲存格！")
        if not (_has_live_call(c["tree"], "sorted") or _has_live_method_call(c["tree"], "raw_data", "sort")):
            return (False, "請在有效程式中呼叫 sorted() 或 .sort() 對 raw_data 排序！")
        for data, exp_lst, exp_rng, bad in (
            (None, [12, 34, 45, 67, 89], "77", None),
            ({"raw_data": [5, 5, 5, 1]}, [1, 5, 5, 5], "4", "77"),
            ({"raw_data": [-3, 20, 7, 14]}, [-3, 7, 14, 20], "23", "77"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=data)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "練習題執行異常或輸出含多餘空行／行末空白！")
            if data is not None and "raw_data" not in r["applied"]:
                return (False, "請保留初始變數 raw_data 並以它進行排序與全距計算！")
            out = r["trimmed"]
            if str(exp_lst) not in out or int(exp_rng) not in _int_tokens(r["lines"][-1]):
                return (False, f"排序結果或全距錯誤：預期包含 {exp_lst} 與全距 {exp_rng}！")
            if bad and (bad in out):
                return (False, "偵測到輸出殘留固定範例值，請改為動態計算！")
        return (True, "raw_data 升序排序與全距計算多測資全過！")

    def _chk_1211_chal(g):
        def _looks_like_float_times(x):
            if "raw_temps" in x["top_names"]:
                return False
            f = _find_top_list_var(x["tree"], min_len=5)
            return bool(f and all(isinstance(v, (int, float)) and type(v) is not bool for v in f[1]) and any(type(v) is float for v in f[1]) and (_has_live_call(x["tree"], "sorted") or _has_live_call(x["tree"], "sort")))

        c = _find_work_cell("挑戰題 12.1.1", _looks_like_float_times)
        if c is None:
            return (False, "請完成 12-1-1 挑戰題（浮點數跑步秒數排序並印前三名）！")
        if not (_has_live_call(c["tree"], "sorted") or _has_live_call(c["tree"], "sort")):
            return (False, "請使用 sorted() 或 .sort() 進行升序排序！")
        found = _find_top_list_var(c["tree"], min_len=5)
        if not found:
            return (False, "請宣告一個至少包含 5 筆數字的跑步成績串列！")
        vname, init_vals = found
        if not all(isinstance(x, (int, float)) and type(x) is not bool for x in init_vals) or not any(type(x) is float for x in init_vals):
            return (False, "跑步秒數串列應包含浮點數成績！")
        r0 = _run_cell_sandbox(c["tree"])
        if not r0["ok"] or not _no_trailing_ws(r0):
            return (False, "挑戰題執行失敗或輸出含行末空白！")
        top3_0 = sorted(init_vals)[:3]
        if any(str(v) not in r0["trimmed"] for v in top3_0):
            return (False, "輸出未完整包含前三名最快秒數！")
        ovr_vals = [14.2, 10.5, 13.1, 11.8, 12.4, 9.9]
        r1 = _run_cell_sandbox(c["tree"], overrides={vname: ovr_vals})
        if not r1["ok"] or vname not in r1["applied"]:
            return (False, "動態測資覆寫失敗，請以宣告的串列變數進行排序！")
        if not all(str(v) in r1["trimmed"] for v in [9.9, 10.5, 11.8]) or "14.2" in r1["trimmed"]:
            return (False, "動態測資驗證未過：輸出必須只包含前三快秒數 [9.9, 10.5, 11.8] 且不含 14.2！")
        return (True, "浮點數跑步成績排序與前三名選取正確！")

    def _chk_1212_fill(g):
        c = _find_work_cell("填空題 12.1.2", lambda x: "cards" in x["top_names"])
        if c is None:
            return (False, "請完成 12-1-2 填空題（單獨一行呼叫 cards.sort()）！")
        if _has_sort_assign_trap(c["tree"], "cards"):
            return (False, "偵測到 cards = cards.sort() 陷阱！.sort() 原地修改且回傳 None，請單獨一行呼叫 cards.sort()！")
        if not _has_live_method_call(c["tree"], "cards", "sort"):
            return (False, "請使用 cards.sort() 進行原地排序，不可改用 sorted()！")
        for ovr, exp in ((None, [1, 2, 4, 7, 9]), ([8, 3, 10, 1, 6], [1, 3, 6, 8, 10])):
            r = _run_cell_sandbox(c["tree"], overrides=({"cards": ovr} if ovr is not None else None))
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／行末空白！")
            if r["env"].get("cards") != exp:
                return (False, f"cards 原地排序結果應為 {exp}！")
            if ovr is not None and r["env"].get("cards") is not r["override_refs"]["cards"]:
                return (False, "必須原地修改原 cards 串列物件，不可重新指派新串列！")
        return (True, "cards.sort() 原地修改正確，避開回傳 None 陷阱！")

    def _chk_1212_prac(g):
        c = _find_work_cell("練習題 12.1.2", lambda x: "ns_lst" in x["top_names"])
        if c is None:
            return (False, "請完成 12-1-2 練習題（ns_lst.sort() 原地排序）！")
        if _has_sort_assign_trap(c["tree"], "ns_lst"):
            return (False, "請勿寫出 ns_lst = ns_lst.sort()，否則會變成 None！")
        if not _has_live_method_call(c["tree"], "ns_lst", "sort"):
            return (False, "本題要求使用 ns_lst.sort() 原地排序！")
        for ovr, exp, bad in (
            (None, [-9, -3, 0, 15, 42], None),
            ([100, 50, 0], [0, 50, 100], "-9"),
            ([9, -12, 4, -5, 2], [-12, -5, 2, 4, 9], "42"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"ns_lst": ovr} if ovr is not None else None))
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／行末空白！")
            if r["env"].get("ns_lst") != exp:
                return (False, f"ns_lst 原地排序結果應為 {exp}！")
            if ovr is not None and r["env"].get("ns_lst") is not r["override_refs"]["ns_lst"]:
                return (False, "必須原地修改原 ns_lst 物件，不可用 sorted() 覆蓋！")
            if str(exp) not in r["trimmed"] or str(exp[0]) not in r["lines"][-1]:
                return (False, "請依序印出排序後串列與第一個元素！")
            if bad and bad in r["trimmed"]:
                return (False, "輸出殘留固定範例值，請改為動態輸出！")
        return (True, "ns_lst.sort() 原地排序與首元素輸出全過！")

    def _chk_1212_chal(g):
        c = _find_work_cell("挑戰題 12.1.2", lambda x: "test_list" in x["top_names"])
        if c is None:
            return (False, "請完成 12-1-2 挑戰題（捕捉 test_list.sort() 回傳 None 並印警告）！")
        if not _has_live_method_call(c["tree"], "test_list", "sort"):
            return (False, "請實際呼叫 test_list.sort() 並接收其回傳值檢查是否為 None！")
        lt = _prune_dead_tree(c["tree"])
        checks_none = False
        assigned_vars = set()
        for n in ast.walk(lt):
            if (
                isinstance(n, ast.Assign)
                and isinstance(n.value, ast.Call)
                and isinstance(n.value.func, ast.Attribute)
                and n.value.func.attr == "sort"
                and isinstance(n.value.func.value, ast.Name)
                and n.value.func.value.id == "test_list"
            ):
                for t in n.targets:
                    if isinstance(t, ast.Name):
                        assigned_vars.add(t.id)
        for n in ast.walk(lt):
            if isinstance(n, ast.Compare):
                has_none = any(isinstance(x, ast.Constant) and x.value is None for x in [n.left] + n.comparators)
                if not has_none:
                    continue
                if any(isinstance(x, ast.Name) and x.id in assigned_vars for x in [n.left] + n.comparators):
                    checks_none = True
                    break
                for x in [n.left] + n.comparators:
                    if (
                        isinstance(x, ast.Call)
                        and isinstance(x.func, ast.Attribute)
                        and x.func.attr == "sort"
                        and isinstance(x.func.value, ast.Name)
                        and x.func.value.id == "test_list"
                    ):
                        checks_none = True
                        break
        if not checks_none:
            return (False, "請將 test_list.sort() 的回傳值與 None 比較（如 ret = test_list.sort(); if ret is None:）！")
        for ovr, exp in ((None, [1, 2, 3, 4, 5]), ([9, 1, 7, 3], [1, 3, 7, 9])):
            r = _run_cell_sandbox(c["tree"], overrides=({"test_list": ovr} if ovr is not None else None))
            if not r["ok"] or not _no_trailing_ws(r):
                return (False, "執行失敗或輸出含行末空白！")
            if r["env"].get("test_list") != exp:
                return (False, f"test_list 執行後應原地排為 {exp}！")
            if ovr is not None and r["env"].get("test_list") is not r["override_refs"]["test_list"]:
                return (False, "test_list 必須是原地修改！")
            if "None" not in r["trimmed"] or "警告" not in r["trimmed"]:
                return (False, "回傳值為 None 時請印出含「警告」與「None」的提示訊息！")
        return (True, "成功捕捉 .sort() 回傳 None 並印出警示！")

    def _chk_1213_fill(g):
        c = _find_work_cell("填空題 12.1.3", lambda x: "board121" in x["top_names"] and "log_order" in x["top_names"])
        if c is None:
            return (False, "請完成 12-1-3 填空題（board121 = sorted(log_order)）！")
        for ovr, orig_exp, srt_exp in (
            (None, [88, 95, 72, 60, 91], [60, 72, 88, 91, 95]),
            ([70, 99, 55, 83], [70, 99, 55, 83], [55, 70, 83, 99]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"log_order": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "請使用 sorted(log_order) 產生新串列，並確認輸出格式乾淨！")
            if r["env"].get("log_order") != orig_exp or r["env"].get("board121") != srt_exp:
                return (False, "log_order 須保持原樣，board121 須為升序新串列！")
            if r["env"].get("board121") is r["env"].get("log_order"):
                return (False, "board121 必須是獨立新串列，不可與 log_order 指向同一物件！")
        return (True, "sorted() 成功建立獨立新串列並完整保留 log_order！")

    def _chk_1213_prac(g):
        c = _find_work_cell("練習題 12.1.3", lambda x: "raw_temps" in x["top_names"])
        if c is None:
            return (False, "請完成 12-1-3 練習題（raw_temps 與 srt_tmps 雙軌保留）！")
        for ovr, orig_exp, srt_exp in (
            (None, [28.5, 23.0, 31.2, 19.8, 25.4], [19.8, 23.0, 25.4, 28.5, 31.2]),
            ([10.0, 5.0, 8.0], [10.0, 5.0, 8.0], [5.0, 8.0, 10.0]),
            ([33.1, 18.4, 29.0, 21.5], [33.1, 18.4, 29.0, 21.5], [18.4, 21.5, 29.0, 33.1]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"raw_temps": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "請使用 sorted(raw_temps) 產生新串列並確認無多餘空行／空白！")
            if r["env"].get("raw_temps") != orig_exp:
                return (False, "raw_temps 必須保持原始採樣順序，不可原地修改！")
            if r["env"].get("srt_tmps") != srt_exp or r["env"].get("srt_tmps") is r["env"].get("raw_temps"):
                return (False, "請將 sorted(raw_temps) 存入 srt_tmps 新串列！")
            if str(orig_exp) not in r["trimmed"] or str(srt_exp) not in r["trimmed"]:
                return (False, "請依序印出原紀錄與排序後結果！")
        return (True, "raw_temps 雙軌保留與 sorted() 排序全過！")

    def _chk_1213_chal(g):
        c = _find_work_cell("挑戰題 12.1.3", lambda x: "arr121" in x["top_names"])
        if c is None:
            return (False, "請完成 12-1-3 挑戰題（sorted() 與 arr121.index() 找極值原始索引）！")
        if not _has_live_method_call(c["tree"], "arr121", "index"):
            return (False, "請使用 arr121.index() 找出極值在原串列中的位置！")
        r0 = _run_cell_sandbox(c["tree"], spy_sorted=True)
        if not r0["ok"] or not _no_trailing_ws(r0) or not r0["sorted_calls"]:
            return (False, "請呼叫 sorted(arr121) 並確保程式無錯誤！")
        arr0 = r0["env"].get("arr121")
        if not _is_int_list(arr0) or len(arr0) < 5 or len(set(arr0)) != len(arr0):
            return (False, "請宣告包含至少 5 個不重複整數的 arr121，且不可破壞原順序！")
        ovr = [40, 99, 15, 72, 3]
        r1 = _run_cell_sandbox(c["tree"], overrides={"arr121": ovr}, spy_sorted=True)
        if not r1["ok"] or "arr121" not in r1["applied"] or r1["env"].get("arr121") != ovr:
            return (False, "arr121 必須保持原始順序，不可使用 .sort() 原地修改！")
        toks = _int_tokens(r1["trimmed"])
        if not all(tok in toks for tok in (3, 4, 99, 1)):
            return (False, "動態測資 [40,99,15,72,3] 應印出最小值 3（索引 4）與最大值 99（索引 1）！")
        return (True, "結合 sorted() 與 arr121.index() 精準定位極值原始索引！")

    def _chk_1214_fill(g):
        c = _find_work_cell("填空題 12.1.4", lambda x: "nums1" in x["top_names"] and "nums2" in x["top_names"])
        if c is None:
            return (False, "請完成 12-1-4 填空題（nums1.sort() 與 srt_nms2 = sorted(nums2)）！")
        if _has_sort_assign_trap(c["tree"], "nums1") or not _has_live_method_call(c["tree"], "nums1", "sort"):
            return (False, "場景 1 請單獨一行呼叫 nums1.sort() 原地修改！")
        for ovr, e1, e2, es2 in (
            (None, [1, 3, 7, 9], [8, 4, 6, 2], [2, 4, 6, 8]),
            ({"nums1": [6, 2, 9, 4], "nums2": [7, 1, 5, 3]}, [2, 4, 6, 9], [7, 1, 5, 3], [1, 3, 5, 7]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "場景 2 請使用 sorted(nums2) 並確認輸出無多餘空行／空白！")
            if r["env"].get("nums1") != e1 or r["env"].get("nums2") != e2 or r["env"].get("srt_nms2") != es2:
                return (False, "nums1、nums2 或 srt_nms2 的結果不符預期！")
            if ovr is not None and r["env"].get("nums1") is not r["override_refs"]["nums1"]:
                return (False, "nums1 必須原地修改（id 不變）！")
            if r["env"].get("srt_nms2") is r["env"].get("nums2"):
                return (False, "srt_nms2 必須是獨立新串列！")
        return (True, "場景 1 原地修改與場景 2 新物件排序皆正確！")

    def _chk_1214_prac(g):
        c = _find_work_cell("練習題 12.1.4", lambda x: "power_list" in x["top_names"])
        if c is None:
            return (False, "請完成 12-1-4 練習題（board2 = sorted(power_list)）！")
        for ovr, orig_exp, max_exp, bad in (
            (None, [2400, 1500, 3200, 1800, 2900], "3200", None),
            ([999, 100, 500], [999, 100, 500], "999", "3200"),
            ([1200, 3800, 2100, 900], [1200, 3800, 2100, 900], "3800", "2400"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"power_list": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "請使用 sorted(power_list) 並確認輸出無多餘空行／空白！")
            if r["env"].get("power_list") != orig_exp or r["env"].get("board2") != sorted(orig_exp):
                return (False, "power_list 須保持原樣，board2 須為 sorted 排序結果！")
            if str(orig_exp[0]) not in r["lines"][0] or max_exp not in r["lines"][-1]:
                return (False, "請分別印出原始第一位玩家戰力與全服最高戰力！")
            if bad and bad in r["trimmed"]:
                return (False, "偵測到輸出殘留固定範例值，請動態取值！")
        return (True, "遊戲戰力排行榜雙軌維護與極值查詢全過！")

    def _chk_1214_chal(g):
        c = _find_work_cell("挑戰題 12.1.4", lambda x: "itms" in x["top_names"] and "items2" in x["top_names"])
        if c is None:
            return (False, "請完成 12-1-4 挑戰題（以 id() 驗證 .sort() 與 sorted() 差異）！")
        if not _has_live_method_call(c["tree"], "itms", "sort") or not _has_live_call(c["tree"], "sorted"):
            return (False, "請對 itms 呼叫 .sort()，並對另一串列呼叫 sorted()！")
        for ovr, exp in ((None, [1, 2, 3, 4, 5, 7, 8, 9]), ([11, 4, 19, 2, 15, 7, 1, 9], [1, 2, 4, 7, 9, 11, 15, 19])):
            r = _run_cell_sandbox(
                c["tree"],
                overrides=({"itms": ovr} if ovr is not None else None),
                spy_sorted=True,
                spy_id=True,
            )
            if not r["ok"] or not _no_trailing_ws(r):
                return (False, "挑戰題執行異常或輸出含行末空白！")
            if len(r["id_calls"]) < 4 or not r["sorted_calls"]:
                return (False, "請呼叫至少 4 次 id() 分別記錄原地排序前後與 sorted() 前後的位址！")
            orig_itms_id = id(r["override_refs"]["itms"]) if ovr is not None else id(r["env"].get("itms"))
            if r["id_calls"].count(orig_itms_id) < 2:
                return (False, "請在 itms.sort() 前後各呼叫一次 id(itms) 驗證原地位址相同！")
            has_sorted_id = any(
                sc.get("arg0_len", -1) >= 2
                and sc.get("arg0_id") in r["id_calls"]
                and sc.get("ret_id") in r["id_calls"]
                for sc in r["sorted_calls"]
            )
            if not has_sorted_id:
                return (False, "請以 id() 比較 sorted() 的輸入串列與回傳新串列位址不同！")
            if r["env"].get("itms") != exp:
                return (False, "itms 應完成原地排序！")
            if ovr is not None and r["env"].get("itms") is not r["override_refs"]["itms"]:
                return (False, "itms 必須是原地修改（記憶體位址不變）！")
            if r["trimmed"].count("True") < 2:
                return (False, "請印出兩個驗證布林結果（皆應為 True）！")
        return (True, "成功以 id() 實證原地排序 O(1) 與副本排序 O(N) 差異！")

    def _chk_1215_fill(g):
        c = _find_work_cell("填空題 12.1.5", lambda x: "is_anagram" in x["top_names"] and "wrd1" in x["top_names"])
        if c is None:
            return (False, "請完成 12-1-5 填空題（is_anagram = sorted(wrd1) == sorted(wrd2)）！")
        for ovr, exp in (
            (None, True),
            ({"wrd1": "triangle", "wrd2": "integral"}, True),
            ({"wrd1": "aab", "wrd2": "abb"}, False),
            ({"wrd1": "apple", "wrd2": "papel"}, True),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or len(r["sorted_calls"]) < 2:
                return (False, "請分別呼叫 sorted(wrd1) 與 sorted(wrd2) 進行易位字比較！")
            val = r["env"].get("is_anagram")
            if type(val) is not bool or val is not exp:
                return (False, "易位字判定錯誤（請勿用 set() 忽略重複字元數量）！")
        return (True, "sorted() 字母易位字檢驗多測資全過！")

    def _chk_1215_prac(g):
        c = _find_work_cell("練習題 12.1.5", lambda x: "raw_list" in x["top_names"])
        if c is None:
            return (False, "請完成 12-1-5 練習題（sorted(set(raw_list))）！")
        if not _has_live_call(c["tree"], "set") or not _has_live_call(c["tree"], "sorted"):
            return (False, "請結合 set() 去重與 sorted() 排序！")
        for ovr, exp in (
            (None, [1, 2, 3, 7, 9]),
            ([10, 10, 10], [10]),
            ([5, 1, 5, 3, 2, 3, 9], [1, 2, 3, 5, 9]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"raw_list": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "執行異常或輸出含多餘空行／空白！")
            if str(exp) not in r["trimmed"]:
                return (False, f"去重並排序結果應為 {exp}！")
        return (True, "集合去重與 sorted() 升序排序整合正確！")

    def _chk_1215_chal(g):
        c = _find_work_cell("挑戰題 12.1.5", lambda x: "pssw" in x["top_names"])
        if c is None:
            return (False, "請完成 12-1-5 挑戰題（密碼字元 sorted 後檢查首字元是否為數字）！")
        r0 = _run_cell_sandbox(c["tree"])
        if not r0["ok"] or not _no_trailing_ws(r0):
            return (False, "原始儲存格執行失敗或含行末空白！")
        for ovr, exp, bad in (
            ({"pssw": "Abc9xyz"}, "合格", "不合格"),
            ({"pssw": "PythonABC"}, "不合格", None),
            ({"pssw": "!0abc"}, "不合格", None),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr, spy_sorted=True)
            if not r["ok"] or not _no_trailing_ws(r) or not r["sorted_calls"]:
                return (False, "請呼叫 sorted(pssw) 檢查重排後首字元！")
            if "pssw" not in r["applied"]:
                return (False, "請使用變數 pssw 儲存密碼字串！")
            out = r["trimmed"]
            if exp == "合格":
                if "合格" not in out or "不合格" in out:
                    return (False, "測資 'Abc9xyz' 排序後首字為 '9'，應印出「合格」！")
            else:
                if "不合格" not in out:
                    return (False, f"測資 {ovr['pssw']!r} 排序後首字元非數字，應印出「不合格」（請勿用 any(isdigit) 誤判）！")
        return (True, "密碼 ASCII 排序首字元數字檢驗全過！")

    def _chk_1216_fill(g):
        c = _find_work_cell("填空題 12.1.6", lambda x: "srt_dt" in x["top_names"] and "raw_pairs" in x["top_names"])
        if c is None:
            return (False, "請完成 12-1-6 填空題（sorted(raw_pairs, key=get_value)）！")
        for ovr, exp in (
            (None, [("B", 5), ("D", 5), ("A", 10), ("C", 10)]),
            ([("Z", 2), ("A", 1), ("M", 2), ("B", 1), ("K", 1)], [("A", 1), ("B", 1), ("K", 1), ("Z", 2), ("M", 2)]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"raw_pairs": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "請使用 sorted(raw_pairs, key=get_value)！")
            if r["sorted_calls"][0]["key"] is None:
                return (False, "必須傳入 key=get_value！")
            if r["env"].get("srt_dt") != exp:
                return (False, f"穩定排序結果應為 {exp}！")
        return (True, "穩定排序驗證完全正確！")

    def _chk_1216_prac(g):
        c = _find_work_cell("練習題 12.1.6", lambda x: "athletes" in x["top_names"])
        if c is None:
            return (False, "請完成 12-1-6 練習題（選手依分數穩定排序）！")
        for ovr, exp in (
            (None, [(80, "T2"), (80, "T4"), (100, "T1"), (100, "T3")]),
            ([(50, "P2"), (50, "P1")], [(50, "P2"), (50, "P1")]),
            ([(90, "Z1"), (70, "B2"), (90, "A3"), (70, "A4")], [(70, "B2"), (70, "A4"), (90, "Z1"), (90, "A3")]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"athletes": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if r["sorted_calls"] and r["sorted_calls"][0]["key"] is None:
                return (False, "請傳入 key= 僅依分數排序，否則同分會誤比選手編號！")
            if str(exp) not in r["trimmed"]:
                return (False, f"穩定排序結果應為 {exp}，請確認同分選手保留原順序！")
        return (True, "選手同分穩定排序多測資全過！")

    def _chk_1216_chal(g):
        def _looks_like_products(x):
            if not _get_live_sort_key_nodes(x["tree"]):
                return False
            f = _find_top_list_var(x["tree"], min_len=6)
            return bool(f and all(isinstance(it, (tuple, list)) and len(it) >= 2 for it in f[1]))

        c = _find_work_cell("挑戰題 12.1.6", _looks_like_products)
        if c is None:
            return (False, "請完成 12-1-6 挑戰題（商品依類別穩定排序）！")
        if not _get_live_sort_key_nodes(c["tree"]):
            return (False, "排序時必須指定 key= 依商品類別排序！")
        found = _find_top_list_var(c["tree"], min_len=6)
        if not found:
            return (False, "請建立包含至少 6 筆 (商品類別, 商品名稱) 的串列！")
        vname, init_vals = found
        cats = {}
        for item in init_vals:
            if isinstance(item, (tuple, list)) and len(item) >= 2:
                cats[item[0]] = cats.get(item[0], 0) + 1
        if not any(cnt >= 3 for cnt in cats.values()):
            return (False, "至少需有 3 件商品屬於同一類別，以驗證穩定排序！")
        r0 = _run_cell_sandbox(c["tree"])
        if not r0["ok"] or not _no_trailing_ws(r0):
            return (False, "原始儲存格執行失敗或含行末空白！")
        ovr = [
            ("文具", "橡皮擦"), ("飲料", "紅茶"), ("文具", "原子筆"),
            ("零食", "餅乾"), ("文具", "鉛筆"), ("飲料", "綠茶"),
        ]
        r1 = _run_cell_sandbox(c["tree"], overrides={vname: ovr})
        if not r1["ok"] or vname not in r1["applied"] or not _no_trailing_ws(r1):
            return (False, "動態測資覆寫失敗或輸出含行末空白！")
        if not _has_subseq_positions(r1["trimmed"], ["橡皮擦", "原子筆", "鉛筆", "餅乾", "紅茶", "綠茶"]):
            return (False, "穩定排序驗證失敗：必須依類別分組排序並保持同類先後順序（橡皮擦 → 原子筆 → 鉛筆 → 餅乾 → 紅茶 → 綠茶）！")
        return (True, "商品類別穩定排序展示正確！")

    test_cases = [
        ("12-1-1", "範例題", "執行範例：升序排序預設行為與極值", 5, ("demo_ss121",),
         lambda g: _check_demo(lambda x: "demo_ss121" in x["top_names"], {"demo_ss121": lambda v: v == [54, 65, 70, 78, 88, 92, 99]})),
        ("12-1-1", "填空題", "sorted() 升序排序與最高身高索引 [-1]", 5, ("srt_hght",), _chk_1211_fill),
        ("12-1-1", "練習題", "整數數列升序排序與全距計算", 5, ("raw_data",), _chk_1211_prac),
        ("12-1-1", "挑戰題", "浮點數跑步成績排序與前三名選取", 5, (), _chk_1211_chal),

        ("12-1-2", "範例題", "執行範例：list.sort() 原地修改與 None", 4, ("demo_ns121", "demo_rval"),
         lambda g: _check_demo(lambda x: "demo_ns121" in x["top_names"], {"demo_ns121": lambda v: v == [10, 20, 30, 40], "demo_rval": lambda v: v is None})),
        ("12-1-2", "填空題", "單獨呼叫 cards.sort() 避開 None 陷阱", 4, ("cards",), _chk_1212_fill),
        ("12-1-2", "練習題", "ns_lst.sort() 原地排序正負數串列", 4, ("ns_lst",), _chk_1212_prac),
        ("12-1-2", "挑戰題", "捕捉 test_list.sort() 回傳 None 警示", 4, ("test_list",), _chk_1212_chal),

        ("12-1-3", "範例題", "執行範例：sorted() 生成獨立新串列", 4, ("demo_o121", "demo_scpy"),
         lambda g: _check_demo(lambda x: "demo_scpy" in x["top_names"], {"demo_o121": lambda v: v == [50, 20, 40, 10, 30], "demo_scpy": lambda v: v == [10, 20, 30, 40, 50]})),
        ("12-1-3", "填空題", "sorted(log_order) 保留原始登記紀錄", 4, ("board121", "log_order"), _chk_1213_fill),
        ("12-1-3", "練習題", "raw_temps 雙軌保留與 sorted() 排序", 4, ("srt_tmps", "raw_temps"), _chk_1213_prac),
        ("12-1-3", "挑戰題", "sorted() 搭配 arr121.index() 找極值索引", 4, ("arr121",), _chk_1213_chal),

        ("12-1-4", "範例題", "執行範例：sort() 與 sorted() 使用時機", 4, ("demo_lrgdt", "demo_rhght"),
         lambda g: _check_demo(lambda x: "demo_rhght" in x["top_names"], {"demo_rhght": lambda v: v == [162, 168, 170, 175, 185]})),
        ("12-1-4", "填空題", "依場景選用 nums1.sort() 與 sorted(nums2)", 4, ("nums1", "srt_nms2"), _chk_1214_fill),
        ("12-1-4", "練習題", "遊戲戰力排行榜 board2 雙軌維護", 4, ("board2", "power_list"), _chk_1214_prac),
        ("12-1-4", "挑戰題", "id() 驗證原地排序與副本排序位址差異", 4, ("itms",), _chk_1214_chal),

        ("12-1-5", "範例題", "執行範例：sorted() 排序字串、元組與集合", 4, ("demo_rwrd", "demo_sslst"),
         lambda g: _check_demo(lambda x: "demo_rwrd" in x["top_names"], {"demo_rwrd": lambda v: v == "aghilmort", "demo_sslst": lambda v: v == [1, 2, 5, 8]})),
        ("12-1-5", "填空題", "sorted() 字母易位字（Anagram）檢驗", 4, ("is_anagram",), _chk_1215_fill),
        ("12-1-5", "練習題", "set() 去重結合 sorted() 升序輸出", 4, ("raw_list",), _chk_1215_prac),
        ("12-1-5", "挑戰題", "密碼 ASCII 排序後首字元數字檢驗", 4, ("pssw",), _chk_1215_chal),

        ("12-1-6", "範例題", "執行範例：Python 穩定排序特性驗證", 4, ("demo_nstu",),
         lambda g: _check_demo(lambda x: "demo_nstu" in x["top_names"], {"demo_nstu": lambda v: v == ["小華", "小明"]})),
        ("12-1-6", "填空題", "穩定排序保留相等鍵值相對順序", 4, ("srt_dt",), _chk_1216_fill),
        ("12-1-6", "練習題", "選手同分成績穩定排序保留登記順序", 4, ("athletes",), _chk_1216_prac),
        ("12-1-6", "挑戰題", "商品類別穩定排序示範", 4, (), _chk_1216_chal),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 sort() 與 sorted() 的記憶體與穩定排序本質！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 就地排序與新串列排序掌握扎實，稍加細心即可滿分！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎排序概念已建立，請留意 .sort() 回傳 None 的考場陷阱！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 12-1：就地排序（sort）與新物件排序（sorted） —— 自動評分報告")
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
        "unit": "12-1",
        "unit_title": "就地排序（sort）與新物件排序（sorted）",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_12_1.py",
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
auto_grade_unit_12_1()

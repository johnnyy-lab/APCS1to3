# ==============================================================================
# 🧪 《PythAPCS123》單元 12-5：APCS 排序實戰應用：區間線段排序、貪婪前導與已排序雙指標 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_12_5.py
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
NOTEBOOK_FILE = "PythAPCS123_12-5_numeric_types_int_and_float.ipynb"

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


def auto_grade_unit_12_5(env=None):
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
        "填空題 12.5.1", "練習題 12.5.1", "挑戰題 12.5.1",
        "填空題 12.5.2", "練習題 12.5.2", "挑戰題 12.5.2",
        "填空題 12.5.3", "練習題 12.5.3", "挑戰題 12.5.3",
        "填空題 12.5.4", "練習題 12.5.4", "挑戰題 12.5.4",
        "填空題 12.5.5", "練習題 12.5.5", "挑戰題 12.5.5",
        "填空題 12.5.6", "練習題 12.5.6", "挑戰題 12.5.6",
    )

    def _chk_1251_fill(g):
        c = _find_work_cell("填空題 12.5.1", lambda x: "srt_sc" in x["top_names"] and "median" in x["top_names"])
        if c is None:
            return (False, "請完成 12-5-1 填空題（sorted 排序與 mid_idx 取中位數）！")
        for ovr, exp_lst, med in (
            (None, [62, 75, 79, 88, 90], 79),
            ([99, 10, 50, 30, 80, 20, 70], [10, 20, 30, 50, 70, 80, 99], 50),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"raw_sc125": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "請使用 sorted(raw_sc125) 與 srt_sc[mid_idx]！")
            if r["env"].get("srt_sc") != exp_lst or r["env"].get("median") != med:
                return (False, f"預期排序 {exp_lst} 與中位數 {med}（切勿寫死索引 [2]）！")
        return (True, "排序取出中位數正確！")

    def _chk_1251_prac(g):
        c = _find_work_cell("練習題 12.5.1", lambda x: "ns_lst125" in x["top_names"])
        if c is None:
            return (False, "請完成 12-5-1 練習題（ns_lst125 連續整數列相鄰判定）！")
        if not (_has_live_call(c["tree"], "sorted") or _has_live_method_call(c["tree"], "ns_lst125", "sort")):
            return (False, "請先對 ns_lst125 進行升序排序！")
        for ovr, exp_lst, is_c in (
            (None, [1, 2, 3, 4, 5], True),
            ([10, 12, 11, 14], [10, 11, 12, 14], False),
            ([9, 7, 8, 6], [6, 7, 8, 9], True),
            ([3, 3, 4, 5], [3, 3, 4, 5], False),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"ns_lst125": ovr} if ovr is not None else None))
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            out = r["trimmed"]
            if str(exp_lst) not in out:
                return (False, f"排序結果應為 {exp_lst}！")
            if is_c:
                if "是連續數列" not in out or "非連續數列" in out:
                    return (False, f"測資 {exp_lst} 應判定為「是連續數列」！")
            else:
                if "非連續數列" not in out:
                    return (False, f"測資 {exp_lst} 應判定為「非連續數列」（重複數值差為 0 不算連續）！")
        return (True, "連續整數列相鄰判定四組測資全過！")

    def _chk_1251_chal(g):
        c = _find_work_cell("挑戰題 12.5.1", lambda x: "levels" in x["top_names"])
        if c is None:
            return (False, "請完成 12-5-1 挑戰題（排序後線性收集重複等級）！")
        for ovr, exp in (
            (None, [15, 42]),
            ([30, 10, 30, 30, 20, 10, 50], [10, 30]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"levels": ovr} if ovr is not None else None))
            if not r["ok"] or not _no_trailing_ws(r):
                return (False, "執行異常或輸出含行末空白！")
            if r["env"].get("duplicates") != exp or str(exp) not in r["trimmed"]:
                return (False, f"重複等級清單 duplicates 應為 {exp}（重複出現三次仍只記一次）！")
        return (True, "排序後相鄰掃描收集重複等級正確！")

    def _chk_1252_fill(g):
        c = _find_work_cell("填空題 12.5.2", lambda x: "is_overlap" in x["top_names"] and "segA" in x["top_names"])
        if c is None:
            return (False, "請完成 12-5-2 填空題（線段重疊判斷與合併終點計算）！")
        for ovr, ov, mrg in (
            (None, True, [2, 9]),
            ({"segA": [1, 10], "segB": [3, 5]}, True, [1, 10]),
            ({"segA": [1, 5], "segB": [5, 8]}, True, [1, 8]),
            ({"segA": [1, 4], "segB": [6, 9]}, False, None),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _no_trailing_ws(r):
                return (False, "執行異常或輸出含行末空白！")
            if r["env"].get("is_overlap") is not ov:
                return (False, f"測資 {ovr} 的 is_overlap 應為 {ov}！")
            if ov and r["env"].get("merged_seg") != mrg:
                return (False, f"合併線段 merged_seg 應為 {mrg}（注意使用 max 處理完全包覆）！")
        return (True, "區間重疊判定與合併終點計算全過！")

    def _chk_1252_prac(g):
        c = _find_work_cell("練習題 12.5.2", lambda x: "intervals" in x["top_names"])
        if c is None:
            return (False, "請完成 12-5-2 練習題（起點排序與排程衝突檢查）！")
        for ovr, exp_lst, has_c in (
            (None, [[9, 11], [10, 12], [14, 16]], True),
            ([[1, 3], [5, 8], [3, 5]], [[1, 3], [3, 5], [5, 8]], False),
            ([[10, 15], [1, 4], [2, 3]], [[1, 4], [2, 3], [10, 15]], True),
            ([[20, 25], [1, 5], [10, 12]], [[1, 5], [10, 12], [20, 25]], False),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"intervals": ovr} if ovr is not None else None))
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            out = r["trimmed"]
            if str(exp_lst) not in out:
                return (False, f"排序結果應為 {exp_lst}！")
            if has_c:
                if "存在重疊衝突" not in out or "順暢無衝突" in out:
                    return (False, f"測資 {exp_lst} 應判定為「存在重疊衝突」！")
            else:
                if "順暢無衝突" not in out or "存在重疊衝突" in out:
                    return (False, f"測資 {exp_lst} 應判定為「所有排程皆順暢無衝突」（端點相接不算重疊）！")
        return (True, "排程起點排序與衝突檢查全過！")

    def _chk_1252_chal(g):
        c = _find_work_cell("挑戰題 12.5.2", lambda x: "bookings" in x["top_names"])
        if c is None:
            return (False, "請完成 12-5-2 挑戰題（線段合併計算不重複佔用總時長）！")
        for ovr, exp, bad in (
            (None, 9, 18),
            ([[10, 20], [12, 15], [1, 4], [3, 6], [25, 28]], 18, 9),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"bookings": ovr} if ovr is not None else None))
            if not r["ok"] or not _no_trailing_ws(r):
                return (False, "執行異常或輸出含行末空白！")
            toks = _int_tokens(r["lines"][-1])
            if exp not in toks or bad in toks:
                return (False, f"不重複總時長應為 {exp} 小時（注意包覆區間須取 max）！")
        return (True, "線段覆蓋合併總時長計算正確！")

    def _chk_1253_fill(g):
        c = _find_work_cell("填空題 12.5.3", lambda x: "cnt125" in x["top_names"] and "lectures" in x["top_names"])
        if c is None:
            return (False, "請完成 12-5-3 填空題（依結束時間排序貪婪挑選演講）！")
        for ovr, exp in (
            (None, 2),
            ([[1, 10], [2, 3], [3, 5], [5, 7]], 3),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"lectures": ovr} if ovr is not None else None))
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if r["env"].get("cnt125") != exp or str(exp) not in r["lines"][-1]:
                return (False, f"最多可聽演講場數應為 {exp}（必須依結束時間 x[1] 排序）！")
        return (True, "貪婪活動選擇（依結束時間排序）正確！")

    def _chk_1253_prac(g):
        c = _find_work_cell("練習題 12.5.3", lambda x: "requests" in x["top_names"])
        if c is None:
            return (False, "請完成 12-5-3 練習題（表演團體結束時間貪婪排程）！")
        for ovr, exp in (
            (None, ["樂團A", "劇團C", "魔術D"]),
            ([("T1", 9, 18), ("T2", 9, 10), ("T3", 10, 11)], ["T2", "T3"]),
            ([("Long", 1, 20), ("S1", 2, 4), ("S2", 3, 6), ("S3", 4, 7), ("S4", 7, 9)], ["S1", "S3", "S4"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"requests": ovr} if ovr is not None else None))
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if str(exp) not in r["trimmed"]:
                return (False, f"預期入選團體為 {exp}！")
        return (True, "表演團體結束時間貪婪排程全過！")

    def _chk_1253_chal(g):
        c = _find_work_cell("挑戰題 12.5.3", lambda x: "shows" in x["top_names"])
        if c is None:
            return (False, "請完成 12-5-3 挑戰題（動畫不重疊挑選與總時數）！")
        for ovr, exp_names, exp_hr in (
            (None, ["動畫甲", "動畫丙", "動畫戊"], "9"),
            ([("X", 1, 12), ("A", 2, 4), ("B", 4, 7), ("C", 6, 9), ("D", 7, 10)], ["A", "B", "D"], "8"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"shows": ovr} if ovr is not None else None))
            if not r["ok"] or not _no_trailing_ws(r):
                return (False, "執行異常或輸出含行末空白！")
            if not _has_subseq_positions(r["trimmed"], exp_names) or int(exp_hr) not in _int_tokens(r["lines"][-1]):
                return (False, f"預期入選 {exp_names} 與總觀看時數 {exp_hr} 小時！")
        return (True, "動畫貪婪挑選與總播映時數計算正確！")

    def _chk_1254_fill(g):
        c = _find_work_cell("填空題 12.5.4", lambda x: "max_gap" in x["top_names"] and "milestones" in x["top_names"])
        if c is None:
            return (False, "請完成 12-5-4 填空題（milestones.sort() 與 range(len - 1)）！")
        for ovr, exp_lst, exp_g in (
            (None, [10, 15, 20, 45, 80], 35),
            ([100, 10, 12, 15], [10, 12, 15, 100], 85),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"milestones": ovr} if ovr is not None else None))
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if r["env"].get("milestones") != exp_lst or r["env"].get("max_gap") != exp_g:
                return (False, f"預期排序 {exp_lst} 與最大落差 {exp_g}！")
        return (True, "數列排序與相鄰最大跨度計算正確！")

    def _chk_1254_prac(g):
        c = _find_work_cell("練習題 12.5.4", lambda x: "ns125" in x["top_names"])
        if c is None:
            return (False, "請完成 12-5-4 練習題（排序後相鄰找全域最小差值）！")
        for ovr, exp_lst, exp_d in (
            (None, [5, 12, 16, 30, 45], 4),
            ([100, 200, 105], [100, 105, 200], 5),
            ([50, 10, 22, 20, 80], [10, 20, 22, 50, 80], 2),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"ns125": ovr} if ovr is not None else None))
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if str(exp_lst) not in r["trimmed"] or exp_d not in _int_tokens(r["lines"][-1]):
                return (False, f"預期排序 {exp_lst} 與最小差值 {exp_d}！")
        return (True, "排序後相鄰線性找最小差值全過！")

    def _chk_1254_chal(g):
        c = _find_work_cell("挑戰題 12.5.4", lambda x: "tms125" in x["top_names"])
        if c is None:
            return (False, "請完成 12-5-4 挑戰題（跑步選手完賽秒數最小差距）！")
        for ovr, p0, p1, g_str in (
            (None, "85.0", "85.2", "0.2"),
            ([30.5, 10.0, 20.4, 20.1, 40.0], "20.1", "20.4", "0.3"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"tms125": ovr} if ovr is not None else None))
            if not r["ok"] or not _no_trailing_ws(r):
                return (False, "執行異常或輸出含行末空白！")
            out = r["trimmed"]
            if p0 not in out or p1 not in out or g_str not in out:
                return (False, f"預期最激烈對手秒數 {p0} vs {p1}，差距 {g_str} 秒！")
        return (True, "跑步秒數排序與最小差距對決正確！")

    def _chk_1255_fill(g):
        c = _find_work_cell("填空題 12.5.5", lambda x: "srt_arr" in x["top_names"] and "tg125" in x["top_names"])
        if c is None:
            return (False, "請完成 12-5-5 填空題（雙指標 left += 1 與 right -= 1）！")
        if not _has_two_pointer_while(c["tree"]) or _has_nested_for(c["tree"]):
            return (False, "請保留有效 while 雙指標相向夾擊迴圈（不可改用雙層 for 暴力解）！")
        for ovr, exp_pair in (
            (None, "(5, 45)"),
            ({"srt_arr": [1, 4, 9, 15, 22, 30], "tg125": 24}, "(9, 15)"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常（請留意勿寫反指標移動造成無窮迴圈）！")
            if exp_pair not in r["trimmed"]:
                return (False, f"預期輸出組合 {exp_pair}！")
        return (True, "雙指標相向夾擊模板填空正確！")

    def _chk_1255_prac(g):
        c = _find_work_cell("練習題 12.5.5", lambda x: "vs" in x["top_names"] and "tg9" in x["top_names"])
        if c is None:
            return (False, "請完成 12-5-5 練習題（排序＋雙指標解 Two Sum）！")
        if not _has_two_pointer_while(c["tree"]) or _has_nested_for(c["tree"]):
            return (False, "本題要求使用 while 雙指標相向夾擊法（勿用假 while 或雙層 for 暴力解）！")
        for ovr, exp in (
            (None, "(10, 25)"),
            ({"vs": [1, 2, 3], "tg9": 10}, "無解"),
            ({"vs": [50, 3, 18, 7, 25], "tg9": 25}, "(7, 18)"),
            ({"vs": [10, 20, 30], "tg9": 20}, "無解"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if exp == "無解":
                if "無解" not in r["trimmed"] or "找到" in r["trimmed"]:
                    return (False, f"測資 {ovr} 應輸出「無解」（注意同元素不可配自己）！")
            else:
                if exp not in r["trimmed"] or "無解" in r["trimmed"]:
                    return (False, f"測資 {ovr} 應輸出「找到： {exp}」！")
        return (True, "排序＋雙指標 Two Sum 四組測資全過！")

    def _chk_1255_chal(g):
        c = _find_work_cell("挑戰題 12.5.5", lambda x: "weights" in x["top_names"])
        if c is None:
            return (False, "請完成 12-5-5 挑戰題（雙指標逼近不超過 100 kg 最佳載重）！")
        if not _has_two_pointer_while(c["tree"]) or _has_nested_for(c["tree"]):
            return (False, "請使用 while 雙指標相向夾擊法逼近最佳載重（不可用雙層 for 暴力解）！")
        for ovr, combo, load in (
            (None, "(35, 65)", "100"),
            ([10, 60, 38, 75, 20, 95], "(38, 60)", "98"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"weights": ovr} if ovr is not None else None))
            if not r["ok"] or not _no_trailing_ws(r):
                return (False, "執行異常或輸出含行末空白！")
            if combo not in r["trimmed"] or int(load) not in _int_tokens(r["trimmed"]):
                return (False, f"預期最佳載重組合 {combo} 與合計 {load} kg！")
        return (True, "雙指標逼近最佳限重裝載組合正確！")

    def _chk_1256_fill(g):
        c = _find_work_cell("填空題 12.5.6", lambda x: "rnkd" in x["top_names"] and "sc125" in x["top_names"])
        if c is None:
            return (False, "請完成 12-5-6 填空題（enumerate 打包與 reverse=True 排序）！")
        for ovr, exp in (
            (None, [(92, 1), (88, 3), (78, 2), (65, 0)]),
            ([50, 80, 95, 70], [(95, 2), (80, 1), (70, 3), (50, 0)]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"sc125": ovr} if ovr is not None else None), spy_sorted=True, spy_enum=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"] or not r["enum_calls"]:
                return (False, "請使用 enumerate(sc125) 並搭配 sorted(..., reverse=True)！")
            if r["sorted_calls"][0]["reverse"] is not True or r["env"].get("rnkd") != exp:
                return (False, f"排行榜結果應為 {exp}！")
        return (True, "enumerate 打包原始索引與降序排列正確！")

    def _chk_1256_prac(g):
        c = _find_work_cell("練習題 12.5.6", lambda x: "msrm" in x["top_names"])
        if c is None:
            return (False, "請完成 12-5-6 練習題（帶原始索引排序定位極值位置）！")
        for ovr, mn_s, mn_i, mx_s, mx_i in (
            (None, "12", "1", "89", "2"),
            ([100, 50], "50", "1", "100", "0"),
            ([30, 80, 10, 60, 95, 25], "10", "2", "95", "4"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"msrm": ovr} if ovr is not None else None), spy_enum=True)
            if not r["ok"] or not _is_clean_output(r) or not r["enum_calls"]:
                return (False, "請使用 enumerate() 保留原始索引並排序！")
            if (
                len(r["lines"]) < 2
                or int(mn_s) not in _int_tokens(r["lines"][0])
                or int(mn_i) not in _int_tokens(r["lines"][0])
                or int(mx_s) not in _int_tokens(r["lines"][1])
                or int(mx_i) not in _int_tokens(r["lines"][1])
            ):
                return (False, f"預期第 1 行含最小值 {mn_s} 索引 {mn_i}，第 2 行含最大值 {mx_s} 索引 {mx_i}！")
        return (True, "帶原始索引排序定位極值位置全過！")

    def _chk_1256_chal(g):
        c = _find_work_cell("挑戰題 12.5.6", lambda x: "sc10" in x["top_names"])
        if c is None:
            return (False, "請完成 12-5-6 挑戰題（分數降序且原始編號升序錄取名單）！")
        for ovr, exp in (
            (None, [2, 1, 4, 0, 3]),
            ([80, 95, 80, 95, 60], [1, 3, 0, 2, 4]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"sc10": ovr} if ovr is not None else None))
            if not r["ok"] or not _no_trailing_ws(r):
                return (False, "執行異常或輸出含行末空白！")
            if str(exp) not in r["trimmed"]:
                return (False, f"錄取順序應為 {exp}（分數降序，同分者原始編號升序，勿純用 reverse=True）！")
        return (True, "成績降序且編號升序之錄取名單完全正確！")

    test_cases = [
        ("12-5-1", "範例題", "執行範例：排序後極值與重複檢查躍遷", 5, ("demo_hdplc",),
         lambda g: _check_demo(lambda x: "demo_hdplc" in x["top_names"], {"demo_hdplc": lambda v: v is True})),
        ("12-5-1", "填空題", "排序取出中位數 median", 5, ("srt_sc", "median"), _chk_1251_fill),
        ("12-5-1", "練習題", "連續整數列相鄰判定", 5, ("ns_lst125",), _chk_1251_prac),
        ("12-5-1", "挑戰題", "排序後線性收集重複等級", 5, ("levels",), _chk_1251_chal),

        ("12-5-2", "範例題", "執行範例：區間依起點排序與重疊檢查", 4, ("demo_intr",),
         lambda g: _check_demo(lambda x: "demo_intr" in x["top_names"], {"demo_intr": lambda v: v[0] == [1, 3]})),
        ("12-5-2", "填空題", "區間重疊與合併終點計算", 4, ("is_overlap", "merged_seg"), _chk_1252_fill),
        ("12-5-2", "練習題", "起點排序與排程衝突檢查", 4, ("intervals",), _chk_1252_prac),
        ("12-5-2", "挑戰題", "線段合併計算不重複佔用總時長", 4, ("bookings",), _chk_1252_chal),

        ("12-5-3", "範例題", "執行範例：貪婪活動選擇演算法", 4, ("demo_slct",),
         lambda g: _check_demo(lambda x: "demo_slct" in x["top_names"], {"demo_slct": lambda v: len(v) == 3})),
        ("12-5-3", "填空題", "結束時間排序與貪婪挑選演講", 4, ("cnt125",), _chk_1253_fill),
        ("12-5-3", "練習題", "表演團體結束時間貪婪入選", 4, ("requests",), _chk_1253_prac),
        ("12-5-3", "挑戰題", "動畫不重疊挑選與總時數計算", 4, ("shows",), _chk_1253_chal),

        ("12-5-4", "範例題", "執行範例：排序後相鄰掃描找最小差值", 4, ("demo_mdff", "demo_bstpr"),
         lambda g: _check_demo(lambda x: "demo_mdff" in x["top_names"], {"demo_mdff": lambda v: v == 1, "demo_bstpr": lambda v: v == (88, 89)})),
        ("12-5-4", "填空題", "數列排序與相鄰最大跨度", 4, ("max_gap",), _chk_1254_fill),
        ("12-5-4", "練習題", "排序後相鄰線性找全域最小差值", 4, ("ns125",), _chk_1254_prac),
        ("12-5-4", "挑戰題", "跑步選手完賽秒數最小差距對決", 4, ("tms125",), _chk_1254_chal),

        ("12-5-5", "範例題", "執行範例：已排序串列雙指標夾擊 Two Sum", 4, ("demo_fndpr",),
         lambda g: _check_demo(lambda x: "demo_fndpr" in x["top_names"], {"demo_fndpr": lambda v: v == (3, 20)})),
        ("12-5-5", "填空題", "已排序序列雙指標相向夾擊移動", 4, ("srt_arr",), _chk_1255_fill),
        ("12-5-5", "練習題", "雙指標 O(N) 極速求解 Two Sum", 4, ("vs", "tg9"), _chk_1255_prac),
        ("12-5-5", "挑戰題", "雙指標逼近不超過 100 kg 最佳載重", 4, ("weights",), _chk_1255_chal),

        ("12-5-6", "範例題", "執行範例：帶原始索引排序技巧", 4, ("demo_findc",),
         lambda g: _check_demo(lambda x: "demo_findc" in x["top_names"], {"demo_findc": lambda v: v == (4, 1)})),
        ("12-5-6", "填空題", "enumerate 打包原始索引與降序排列", 4, ("rnkd",), _chk_1256_fill),
        ("12-5-6", "練習題", "帶原始索引排序定位極值位置", 4, ("msrm",), _chk_1256_prac),
        ("12-5-6", "挑戰題", "成績降序且編號升序錄取名單", 4, ("sc10",), _chk_1256_chal),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通區間合併、貪婪排程與雙指標夾擊，具備 APCS 實戰戰力！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 排序前處理與相鄰掃描掌握純熟，細心驗證邊界即可滿分！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 已掌握排序解題骨架，請多加留意活動排程依結束時間排序！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 12-5：APCS 排序實戰應用：區間線段排序、貪婪前導與已排序雙指標 —— 自動評分報告")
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
        "unit": "12-5",
        "unit_title": "APCS 排序實戰應用：區間線段排序、貪婪前導與已排序雙指標",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_12_5.py",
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
auto_grade_unit_12_5()

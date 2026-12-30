# ==============================================================================
# 🧪 《PythAPCS123》單元 12-2：降序排序、字串字典序與數值轉型陷阱 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_12_2.py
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
NOTEBOOK_FILE = "PythAPCS123_12-2_numeric_types_int_and_float.ipynb"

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


def auto_grade_unit_12_2(env=None):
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
        "填空題 12.2.1", "練習題 12.2.1", "挑戰題 12.2.1",
        "填空題 12.2.2", "練習題 12.2.2", "挑戰題 12.2.2",
        "填空題 12.2.3", "練習題 12.2.3", "挑戰題 12.2.3",
        "填空題 12.2.4", "練習題 12.2.4", "挑戰題 12.2.4",
        "填空題 12.2.5", "練習題 12.2.5", "挑戰題 12.2.5",
        "填空題 12.2.6", "練習題 12.2.6", "挑戰題 12.2.6",
    )

    def _chk_1221_fill(g):
        c = _find_work_cell("填空題 12.2.1", lambda x: "rnkd_bds" in x["top_names"] and "bids" in x["top_names"])
        if c is None:
            return (False, "請完成 12-2-1 填空題（sorted(bids, reverse=True)）！")
        for ovr, exp in (
            (None, [950, 620, 480, 230, 150]),
            ([300, 120, 880, 450, 210], [880, 450, 300, 210, 120]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"bids": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "請使用 sorted(bids, reverse=True) 並確認輸出無多餘空行／空白！")
            if r["sorted_calls"][0]["reverse"] is not True:
                return (False, "必須指定 reverse=True 進行降序排序！")
            if r["env"].get("rnkd_bds") != exp or str(exp[0]) not in r["lines"][-1]:
                return (False, f"降序結果應為 {exp}，最高出價應為 {exp[0]}！")
        return (True, "sorted(..., reverse=True) 降序排序正確！")

    def _chk_1221_prac(g):
        c = _find_work_cell("練習題 12.2.1", lambda x: "sc122" in x["top_names"])
        if c is None:
            return (False, "請完成 12-2-1 練習題（sc122.sort(reverse=True)）！")
        if _has_sort_assign_trap(c["tree"], "sc122") or not _has_live_method_call(c["tree"], "sc122", "sort"):
            return (False, "請單獨呼叫 sc122.sort(reverse=True) 原地降序排序！")
        for ovr, exp, top3 in (
            (None, [35, 28, 24, 18, 12], "87"),
            ([10, 20, 30], [30, 20, 10], "60"),
            ([15, 40, 8, 25, 32], [40, 32, 25, 15, 8], "97"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"sc122": ovr} if ovr is not None else None))
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if r["env"].get("sc122") != exp:
                return (False, f"sc122 降序結果應為 {exp}！")
            if ovr is not None and r["env"].get("sc122") is not r["override_refs"]["sc122"]:
                return (False, "必須原地修改 sc122 串列！")
            if str(exp) not in r["trimmed"] or int(top3) not in _int_tokens(r["lines"][-1]):
                return (False, f"輸出應包含 {exp} 與前三名總和 {top3}！")
        return (True, "sc122.sort(reverse=True) 原地降序與前三名總和全過！")

    def _chk_1221_chal(g):
        c = _find_work_cell("挑戰題 12.2.1", lambda x: "coins" in x["top_names"])
        if c is None:
            return (False, "請完成 12-2-1 挑戰題（硬幣面額降序排序與前二大合計）！")
        if not (_has_live_call(c["tree"], "sorted") or _has_live_method_call(c["tree"], "coins", "sort")):
            return (False, "請呼叫 sorted() 或 .sort() 進行降序排序！")
        for ovr, exp, tot in (
            (None, [50, 20, 10, 5, 1], "70"),
            ([5, 100, 1, 25, 50], [100, 50, 25, 5, 1], "150"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"coins": ovr} if ovr is not None else None))
            if not r["ok"] or not _no_trailing_ws(r):
                return (False, "執行異常或輸出含行末空白！")
            if str(exp) not in r["trimmed"] or int(tot) not in _int_tokens(r["trimmed"]):
                return (False, f"輸出應包含降序面額 {exp} 與前兩大合計 {tot}！")
        return (True, "貪婪硬幣面額降序排序與合計正確！")

    def _chk_1222_fill(g):
        c = _find_work_cell("填空題 12.2.2", lambda x: "alph_ordr" in x["top_names"] and "languages" in x["top_names"])
        if c is None:
            return (False, "請完成 12-2-2 填空題（alph_ordr = sorted(languages)）！")
        for ovr, exp in (
            (None, ["basic", "c", "java", "pascal", "python"]),
            (["rust", "go", "dart", "swift", "ada"], ["ada", "dart", "go", "rust", "swift"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"languages": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "請使用 sorted(languages) 並確認輸出無多餘空行／空白！")
            if r["env"].get("alph_ordr") != exp or exp[0] not in r["lines"][-1]:
                return (False, f"字典序結果應為 {exp}，首位語言應為 {exp[0]!r}！")
        return (True, "單字字典序排序正確！")

    def _chk_1222_prac(g):
        c = _find_work_cell("練習題 12.2.2", lambda x: "raw_words" in x["top_names"])
        if c is None:
            return (False, "請完成 12-2-2 練習題（raw_words 字典序與末字特徵）！")
        for ovr, exp, ch, ln_s in (
            (None, ["ant", "bear", "dog", "monkey", "zebra"], "z", "5"),
            (["cat", "car", "can"], ["can", "car", "cat"], "c", "3"),
            (["pear", "fig", "plum", "kiwi"], ["fig", "kiwi", "pear", "plum"], "p", "4"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"raw_words": ovr} if ovr is not None else None))
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if str(exp) not in r["trimmed"]:
                return (False, f"預期排序結果應為 {exp}！")
            if len(r["lines"]) < 3 or ch not in r["lines"][1] or ln_s not in r["lines"][2]:
                return (False, "請依序印出排序結果、最後單字首字母與長度！")
        return (True, "raw_words 字典序與末位單字特徵擷取全過！")

    def _chk_1222_chal(g):
        c = _find_work_cell("挑戰題 12.2.2", lambda x: "wordA" in x["top_names"] and "wordB" in x["top_names"])
        if c is None:
            return (False, "請完成 12-2-2 挑戰題（逐字元比較 wordA 與 wordB 找出相異索引）！")
        if not _has_live_node(c["tree"], (ast.For, ast.While)):
            return (False, "請使用迴圈逐字元比較 wordA 與 wordB！")
        r0 = _run_cell_sandbox(c["tree"])
        if not r0["ok"] or not _no_trailing_ws(r0):
            return (False, "原始儲存格執行失敗或含行末空白！")
        for ovr, must_idx, must_ch in (
            ({"wordA": "apple", "wordB": "apricot"}, 2, "r"),
            ({"wordA": "hello", "wordB": "hello"}, None, "兩者完全相同"),
            ({"wordA": "cat", "wordB": "catalog"}, None, None),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=ovr)
            if not r["ok"] or not _no_trailing_ws(r):
                return (False, f"測資 {ovr} 執行失敗（請注意前綴相同時不可 IndexError）！")
            if must_idx is not None and must_idx not in _int_tokens(r["trimmed"]):
                return (False, f"測資 {ovr} 輸出應包含相異索引 {must_idx}！")
            if must_ch and must_ch not in r["trimmed"]:
                return (False, f"測資 {ovr} 輸出應包含 {must_ch!r}！")
        return (True, "逐字元字典序比較驗證器三組邊界全過！")

    def _chk_1223_fill(g):
        c = _find_work_cell("填空題 12.2.3", lambda x: "cln_ns" in x["top_names"] and "rawinptdt" in x["top_names"])
        if c is None:
            return (False, "請完成 12-2-3 填空題（[int(x) for x in rawinptdt]）！")
        for ovr, exp in (
            (None, [3, 9, 45, 88, 120]),
            (["100", "2", "19", "3"], [2, 3, 19, 100]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"rawinptdt": ovr} if ovr is not None else None))
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            val = r["env"].get("cln_ns")
            if not _is_int_list(val) or val != exp:
                return (False, f"cln_ns 必須為轉型後的整數串列 {exp}（切勿保留字串）！")
        return (True, "文字數字轉型 int 防禦與升序排序正確！")

    def _chk_1223_prac(g):
        c = _find_work_cell("練習題 12.2.3", lambda x: "token_list" in x["top_names"])
        if c is None:
            return (False, "請完成 12-2-3 練習題（token_list 轉整數後降序排序）！")
        for ovr, exp in (
            (None, [100, 25, 12, 7, 3]),
            (["50", "5", "500"], [500, 50, 5]),
            (["9", "100", "20", "3"], [100, 20, 9, 3]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"token_list": ovr} if ovr is not None else None))
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if str(exp) not in r["trimmed"]:
                return (False, f"必須輸出降序整數串列 {exp}！")
        return (True, "字串數字轉整數降序排序多測資全過！")

    def _chk_1223_chal(g):
        c = _find_work_cell("挑戰題 12.2.3", lambda x: "records" in x["top_names"])
        if c is None:
            return (False, "請完成 12-2-3 挑戰題（對比字串與整數排序首位差距）！")
        for ovr, w_exp, r_exp, d_exp in (
            (None, ["105", "12", "23", "5", "8", "90"], [5, 8, 12, 23, 90, 105], "100"),
            (["200", "9", "35", "4"], ["200", "35", "4", "9"], [4, 9, 35, 200], "196"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"records": ovr} if ovr is not None else None))
            if not r["ok"] or not _no_trailing_ws(r):
                return (False, "執行異常或輸出含行末空白！")
            out = r["trimmed"]
            if str(w_exp) not in out or str(r_exp) not in out or int(d_exp) not in _int_tokens(out):
                return (False, f"輸出應包含錯誤排序 {w_exp}、正確排序 {r_exp} 與差值 {d_exp}！")
        return (True, "成功對比字串與數值排序首位差距！")

    def _chk_1224_fill(g):
        c = _find_work_cell("填空題 12.2.4", lambda x: "srt_tgs" in x["top_names"] and "tags" in x["top_names"])
        if c is None:
            return (False, "請完成 12-2-4 填空題（srt_tgs = sorted(tags)）！")
        for ovr, exp in (
            (None, ["AI", "Data", "algorithm", "python"]),
            (["zebra", "Beta", "alpha", "Alpha"], ["Alpha", "Beta", "alpha", "zebra"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"tags": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "請使用 sorted(tags) 進行標準 ASCII 排序！")
            if r["env"].get("srt_tgs") != exp or exp[0] not in r["lines"][-1]:
                return (False, f"ASCII 排序結果應為 {exp}！")
        return (True, "大小寫混合標準 ASCII 排序正確！")

    def _chk_1224_prac(g):
        c = _find_work_cell("練習題 12.2.4", lambda x: "code_names" in x["top_names"])
        if c is None:
            return (False, "請完成 12-2-4 練習題（code_names 排序與大寫開頭統計）！")
        for ovr, exp, cnt in (
            (None, ["Canada", "UK", "USA", "japan", "taiwan"], "3"),
            (["brazil", "France"], ["France", "brazil"], "1"),
            (["korea", "Italy", "spain", "Germany"], ["Germany", "Italy", "korea", "spain"], "2"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"code_names": ovr} if ovr is not None else None))
            if not r["ok"] or not _is_clean_output(r):
                return (False, "執行異常或輸出含多餘空行／空白！")
            if str(exp) not in r["trimmed"] or int(cnt) not in _int_tokens(r["lines"][-1]):
                return (False, f"預期排序 {exp} 與大寫開頭個數 {cnt}！")
        return (True, "國家名稱 ASCII 排序與大寫統計全過！")

    def _chk_1224_chal(g):
        c = _find_work_cell("挑戰題 12.2.4", lambda x: "usrs" in x["top_names"])
        if c is None:
            return (False, "請完成 12-2-4 挑戰題（大小寫帳號分層排序並合併）！")
        if not (_has_live_call(c["tree"], "isupper") or _has_live_call(c["tree"], "islower") or _has_live_node(c["tree"], ast.Compare)):
            return (False, "請實作大寫與小寫開頭帳號的分層篩選邏輯！")
        for ovr, exp in (
            (None, ["Alice", "Charlie", "bob", "david", "john"]),
            (["zoe", "Ben", "amy", "Ada", "carl"], ["Ada", "Ben", "amy", "carl", "zoe"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"usrs": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _no_trailing_ws(r) or len(r["sorted_calls"]) < 2:
                return (False, "請分別對大寫與小寫帳號進行 sorted() 排序後再合併！")
            has_upper_sort = any(
                sc.get("arg0_items") is not None
                and len(sc["arg0_items"]) >= 2
                and all(isinstance(x, str) and x and x[0].isupper() for x in sc["arg0_items"])
                for sc in r["sorted_calls"]
            )
            has_lower_sort = any(
                sc.get("arg0_items") is not None
                and len(sc["arg0_items"]) >= 2
                and all(isinstance(x, str) and x and x[0].islower() for x in sc["arg0_items"])
                for sc in r["sorted_calls"]
            )
            if not (has_upper_sort and has_lower_sort):
                return (False, "請分別挑出大寫開頭與小寫開頭帳號並各自排序後再合併！")
            if str(exp) not in r["trimmed"]:
                return (False, f"分層合併結果應為 {exp}！")
        return (True, "大小寫分層獨立排序並合併正確！")

    def _chk_1225_fill(g):
        c = _find_work_cell("填空題 12.2.5", lambda x: "hot_cld" in x["top_names"] and "invert_sign" in x["top_names"])
        if c is None:
            return (False, "請完成 12-2-5 填空題（定義 invert_sign 並傳入 key=invert_sign）！")
        for ovr, exp in (
            (None, [31.0, 29.8, 24.5, 22.0, 18.2]),
            ([12.5, 38.0, 5.5, 27.2], [38.0, 27.2, 12.5, 5.5]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"tmpr": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "執行異常或未呼叫 sorted()！")
            inv = r["env"].get("invert_sign")
            if not callable(inv) or inv(10) != -10 or inv(-3.5) != 3.5:
                return (False, "invert_sign(t) 必須回傳 -t！")
            sc0 = r["sorted_calls"][0]
            if sc0["key"] is not inv or sc0["reverse"] is True:
                return (False, "請使用 key=invert_sign 降序排序（不要改用 reverse=True）！")
            if r["env"].get("hot_cld") != exp:
                return (False, f"hot_cld 結果應為 {exp}！")
        return (True, "invert_sign 負號取反與降序排序正確！")

    def _chk_1225_prac(g):
        c = _find_work_cell("練習題 12.2.5", lambda x: "altitudes" in x["top_names"])
        if c is None:
            return (False, "請完成 12-2-5 練習題（negative_key 高度降序與前兩名差距）！")
        for ovr, exp, gap in (
            (None, [4200, 3500, 2100, 1200, 800], "700"),
            ([100, 95], [100, 95], "5"),
            ([500, 1800, 300, 1100], [1800, 1100, 500, 300], "700"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"altitudes": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "執行異常或未呼叫 sorted()！")
            nk = r["env"].get("negative_key")
            if not callable(nk) or nk(50) != -50:
                return (False, "請定義 negative_key(x) 回傳 -x！")
            sc0 = r["sorted_calls"][0]
            if sc0["key"] is not nk or sc0["reverse"] is True:
                return (False, "請傳入 key=negative_key（不要使用 reverse=True）！")
            if str(exp) not in r["trimmed"] or int(gap) not in _int_tokens(r["lines"][-1]):
                return (False, f"預期降序 {exp} 與前兩名差距 {gap}！")
        return (True, "negative_key 高度降序與差距計算全過！")

    def _chk_1225_chal(g):
        c = _find_work_cell("挑戰題 12.2.5", lambda x: "profits" in x["top_names"])
        if c is None:
            return (False, "請完成 12-2-5 挑戰題（負號取反函數排序利潤）！")
        if not _has_live_node(c["tree"], ast.FunctionDef, keep_defs=True):
            return (False, "請定義一個負號取反的具名函數！")
        for ovr, exp, mn in (
            (None, [4500, 2800, 1200, 0, -100, -300], "-300"),
            ([500, -800, 2000, -50, 100], [2000, 500, 100, -50, -800], "-800"),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"profits": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _no_trailing_ws(r):
                return (False, "執行異常或輸出含行末空白！")
            si = _inspect_sort_call(c["tree"], r, "profits")
            if not si["found"] or not callable(si["key"]) or si["reverse"] is True or si["key"](100) != -100:
                return (False, "請將負號取反函數傳入 key=（sorted 或 .sort 皆可），不要改用 reverse=True！")
            if str(exp) not in r["trimmed"] or int(mn) not in _int_tokens(r["lines"][-1]):
                return (False, f"預期降序 {exp} 與最大虧損 {mn}！")
        return (True, "負號取反函數利潤降序排序正確！")

    def _chk_1226_fill(g):
        c = _find_work_cell("填空題 12.2.6", lambda x: "srt_nms122" in x["top_names"] and "nms" in x["top_names"])
        if c is None:
            return (False, "請完成 12-2-6 填空題（sorted(nms, key=str.lower) 不加括號）！")
        for ovr, exp in (
            (None, ["Alice", "alice", "bob", "Charlie", "dave"]),
            (["Zoe", "bob", "Alice", "charlie", "Bob"], ["Alice", "bob", "Bob", "charlie", "Zoe"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"nms": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "請使用 sorted(nms, key=str.lower)（注意不要加括號 ()）！")
            if r["sorted_calls"][0]["key"] is not str.lower:
                return (False, "key 必須直接傳入 str.lower 函數名牌（不加括號）！")
            if r["env"].get("srt_nms122") != exp:
                return (False, f"排序結果應為 {exp}（保留原大小寫與穩定性）！")
        return (True, "key=str.lower 不分大小寫穩定排序正確！")

    def _chk_1226_prac(g):
        c = _find_work_cell("練習題 12.2.6", lambda x: "cities" in x["top_names"])
        if c is None:
            return (False, "請完成 12-2-6 練習題（cities 不分大小寫排序）！")
        for ovr, exp in (
            (None, ["amsterdam", "Berlin", "London", "paris", "tokyo"]),
            (["New York", "bangkok"], ["bangkok", "New York"]),
            (["Zurich", "osaka", "Athens", "seoul"], ["Athens", "osaka", "seoul", "Zurich"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"cities": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _is_clean_output(r) or not r["sorted_calls"]:
                return (False, "請使用 sorted(cities, key=str.lower)！")
            if r["sorted_calls"][0]["key"] is not str.lower:
                return (False, "必須使用 key=str.lower！")
            if str(exp) not in r["trimmed"] or exp[0] not in r["lines"][-1]:
                return (False, f"預期排序 {exp} 與第一個城市 {exp[0]}！")
        return (True, "城市名單大小寫不敏感排序全過！")

    def _chk_1226_chal(g):
        c = _find_work_cell("挑戰題 12.2.6", lambda x: "vocabulary" in x["top_names"])
        if c is None:
            return (False, "請完成 12-2-6 挑戰題（key=str.lower 搭配 reverse=True）！")
        for ovr, exp in (
            (None, ["zebra", "Dog", "Cat", "bear", "Ant"]),
            (["Beta", "alpha", "Gamma", "delta"], ["Gamma", "delta", "Beta", "alpha"]),
        ):
            r = _run_cell_sandbox(c["tree"], overrides=({"vocabulary": ovr} if ovr is not None else None), spy_sorted=True)
            if not r["ok"] or not _no_trailing_ws(r):
                return (False, "執行異常或輸出含行末空白！")
            si = _inspect_sort_call(c["tree"], r, "vocabulary")
            if not si["found"] or si["key"] is not str.lower or si["reverse"] is not True:
                return (False, "必須同時指定 key=str.lower 與 reverse=True（sorted 或 .sort 皆可）！")
            if str(exp) not in r["trimmed"]:
                return (False, f"預期反向降序結果為 {exp}！")
        return (True, "反向降序不分大小寫排序正確！")

    test_cases = [
        ("12-2-1", "範例題", "執行範例：reverse=True 降序排序", 5, ("demo_b122", "demo_iwght"),
         lambda g: _check_demo(lambda x: "demo_b122" in x["top_names"], {"demo_b122": lambda v: v == [4200, 3500, 2100, 1200, 800]})),
        ("12-2-1", "填空題", "sorted(..., reverse=True) 降序排序", 5, ("rnkd_bds",), _chk_1221_fill),
        ("12-2-1", "練習題", "sc122.sort(reverse=True) 原地降序", 5, ("sc122",), _chk_1221_prac),
        ("12-2-1", "挑戰題", "硬幣面額降序排序與前兩大合計", 5, ("coins",), _chk_1221_chal),

        ("12-2-2", "範例題", "執行範例：字串字典序與前綴字規則", 4, ("demo_sfrts",),
         lambda g: _check_demo(lambda x: "demo_sfrts" in x["top_names"], {"demo_sfrts": lambda v: v == ["apple", "avocado", "banana", "blueberry", "cherry"]})),
        ("12-2-2", "填空題", "單字清單字典序排序 alph_ordr", 4, ("alph_ordr",), _chk_1222_fill),
        ("12-2-2", "練習題", "raw_words 字典序排序與末字特徵", 4, ("raw_words",), _chk_1222_prac),
        ("12-2-2", "挑戰題", "逐字元 ASCII 比對找出相異索引", 4, ("wordA", "wordB"), _chk_1222_chal),

        ("12-2-3", "範例題", "執行範例：文字數字陷阱與 int 轉型", 4, ("demo_ssrt", "demo_isrt"),
         lambda g: _check_demo(lambda x: "demo_isrt" in x["top_names"], {"demo_isrt": lambda v: v == [2, 5, 15, 30, 100]})),
        ("12-2-3", "填空題", "文字數字轉型 int 排序 cln_ns", 4, ("cln_ns",), _chk_1223_fill),
        ("12-2-3", "練習題", "token_list 轉整數後降序排序", 4, ("token_list",), _chk_1223_prac),
        ("12-2-3", "挑戰題", "對比字串與數值排序首位差距", 4, ("records",), _chk_1223_chal),

        ("12-2-4", "範例題", "執行範例：大小寫混合 ASCII 排序", 4, ("demo_smxd",),
         lambda g: _check_demo(lambda x: "demo_smxd" in x["top_names"], {"demo_smxd": lambda v: v == ["Apple", "Cat", "Zebra", "apple", "banana"]})),
        ("12-2-4", "填空題", "標準 ASCII 大寫優先排序 srt_tgs", 4, ("srt_tgs",), _chk_1224_fill),
        ("12-2-4", "練習題", "國家名稱排序與大寫開頭統計", 4, ("code_names",), _chk_1224_prac),
        ("12-2-4", "挑戰題", "帳號清單大小寫分層排序合併", 4, ("usrs",), _chk_1224_chal),

        ("12-2-5", "範例題", "執行範例：負號取反技巧實現逆序", 4, ("demo_cdesc",),
         lambda g: _check_demo(lambda x: "demo_cdesc" in x["top_names"], {"demo_cdesc": lambda v: v == [99, 42, 15, 8, 3]})),
        ("12-2-5", "填空題", "invert_sign 負號取反氣溫降序", 4, ("hot_cld",), _chk_1225_fill),
        ("12-2-5", "練習題", "negative_key 高度降序與差距", 4, ("altitudes",), _chk_1225_prac),
        ("12-2-5", "挑戰題", "負號取反函數排序利潤找最大虧損", 4, ("profits",), _chk_1225_chal),

        ("12-2-6", "範例題", "執行範例：key=str.lower 不分大小寫排序", 4, ("demo_cisrt",),
         lambda g: _check_demo(lambda x: "demo_cisrt" in x["top_names"], {"demo_cisrt": lambda v: v == ["ant", "Apple", "Avocado", "banana", "Blueberry", "cat"]})),
        ("12-2-6", "填空題", "key=str.lower 不加括號姓名排序", 4, ("srt_nms122",), _chk_1226_fill),
        ("12-2-6", "練習題", "城市名單大小寫不敏感排序", 4, ("cities",), _chk_1226_prac),
        ("12-2-6", "挑戰題", "key=str.lower 搭配 reverse=True 降序", 4, ("vocabulary",), _chk_1226_chal),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底識破字串字典序天坑與大小寫陷阱，排序防禦力滿點！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 降序排列與數值轉型掌握純熟，細心檢查即可滿分！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 已建立字典序基礎，請小心 '100' < '2' 的世紀陷阱！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 12-2：降序排序、字串字典序與數值轉型陷阱 —— 自動評分報告")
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
        "unit": "12-2",
        "unit_title": "降序排序、字串字典序與數值轉型陷阱",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_12_2.py",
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
auto_grade_unit_12_2()

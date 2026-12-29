# ==============================================================================
# 🧪 《PythAPCS123》單元 5-4：笛摩根定律的邏輯改寫 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_5_4.py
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
NOTEBOOK_FILE = "PythAPCS123_5-4_demorgans_laws.ipynb"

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



def auto_grade_unit_5_4(env=None):
    import io
    import copy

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
        return cell["is_demo"] or "[2] Code 範例區" in _comment_lines(cell["src"])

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

    def _has_call(tree, name):
        for n in ast.walk(tree):
            if isinstance(n, ast.Call):
                if isinstance(n.func, ast.Name) and n.func.id == name:
                    return True
                if isinstance(n.func, ast.Attribute) and n.func.attr == name:
                    return True
        return False

    def _assign_node_of(tree, target_name):
        for stmt in reversed(tree.body):
            if isinstance(stmt, ast.Assign):
                for t in stmt.targets:
                    if isinstance(t, ast.Name) and t.id == target_name:
                        return stmt.value
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.target.id == target_name:
                return stmt.value
        return None

    def _has_ast_type(node, types):
        if node is None:
            return False
        return any(isinstance(n, types) for n in ast.walk(node))

    def _is_static_false(node):
        return isinstance(node, ast.Constant) and not bool(node.value)

    def _is_static_true(node):
        return isinstance(node, ast.Constant) and bool(node.value)

    def _prune_dead_stmts(stmts):
        out = []
        for s in stmts:
            if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(s, ast.If):
                if _is_static_false(s.test):
                    out.extend(_prune_dead_stmts(s.orelse))
                    continue
                if _is_static_true(s.test):
                    out.extend(_prune_dead_stmts(s.body))
                    continue
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                ns.orelse = _prune_dead_stmts(s.orelse)
                out.append(ns)
                continue
            if isinstance(s, ast.While):
                if _is_static_false(s.test):
                    out.extend(_prune_dead_stmts(s.orelse))
                    continue
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                ns.orelse = _prune_dead_stmts(s.orelse)
                out.append(ns)
                continue
            if isinstance(s, (ast.For, ast.AsyncFor)):
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                ns.orelse = _prune_dead_stmts(s.orelse)
                out.append(ns)
                continue
            if isinstance(s, (ast.With, ast.AsyncWith)):
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                out.append(ns)
                continue
            if isinstance(s, ast.Try):
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                ns.orelse = _prune_dead_stmts(s.orelse)
                ns.finalbody = _prune_dead_stmts(s.finalbody)
                ns.handlers = []
                for h in s.handlers:
                    nh = copy.copy(h)
                    nh.body = _prune_dead_stmts(h.body)
                    ns.handlers.append(nh)
                out.append(ns)
                continue
            out.append(s)
        return out

    def _prune_dead_tree(tree):
        return ast.Module(body=_prune_dead_stmts(tree.body), type_ignores=[])

    def _expand_expr(live, expr, depth=0):
        if expr is None or depth > 6:
            return expr
        if isinstance(expr, ast.Name):
            rhs = _assign_node_of(live, expr.id)
            if rhs is not None and not (isinstance(rhs, ast.Name) and rhs.id == expr.id):
                return _expand_expr(live, rhs, depth + 1)
        return expr

    def _check_dual_demorgan_print(live):
        if not (_has_ast_type(live, ast.And) and _has_ast_type(live, ast.Or)):
            return False, "請同時撰寫含 and 的左式與含 or 的右式進行驗證"
        prints = [n for n in ast.walk(live) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "print"]
        if not prints:
            return False, "請使用 print() 輸出左式與右式的結果"
        for pc in prints:
            if len(pc.args) >= 2:
                a0, a1 = pc.args[0], pc.args[1]
                if ast.dump(a0) == ast.dump(a1):
                    return False, "請分別計算並輸出左式與右式，不可重複印出同一變數或運算式"
                e0, e1 = _expand_expr(live, a0), _expand_expr(live, a1)
                has_and_0, has_or_0 = _has_ast_type(e0, ast.And), _has_ast_type(e0, ast.Or)
                has_and_1, has_or_1 = _has_ast_type(e1, ast.And), _has_ast_type(e1, ast.Or)
                if (has_and_0 and has_or_1) or (has_or_0 and has_and_1):
                    return True, ""
            elif len(pc.args) == 1 and isinstance(pc.args[0], ast.JoinedStr):
                fvals = [v.value for v in pc.args[0].values if isinstance(v, ast.FormattedValue)]
                if len(fvals) >= 2 and ast.dump(fvals[0]) != ast.dump(fvals[1]):
                    e0, e1 = _expand_expr(live, fvals[0]), _expand_expr(live, fvals[1])
                    if (_has_ast_type(e0, ast.And) and _has_ast_type(e1, ast.Or)) or (_has_ast_type(e0, ast.Or) and _has_ast_type(e1, ast.And)):
                        return True, ""
        return False, "請分別輸出一個含 and 的左式與一個含 or 的右式（不可只重複印出同一邊）"

    def _rewrite_overrides(tree, overrides):
        mod = copy.deepcopy(tree)
        replaced = set()
        new_body = []
        for stmt in mod.body:
            if isinstance(stmt, ast.Assert):
                continue
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                tgt = stmt.targets[0]
                if isinstance(tgt, ast.Name) and tgt.id in overrides and tgt.id not in replaced:
                    nm = tgt.id
                    replaced.add(nm)
                    ns = ast.Assign(
                        targets=[ast.Name(id=nm, ctx=ast.Store())],
                        value=ast.parse(repr(overrides[nm]), mode="eval").body,
                    )
                    ast.copy_location(ns, stmt)
                    new_body.append(ns)
                    continue
                if (
                    isinstance(tgt, (ast.Tuple, ast.List))
                    and isinstance(stmt.value, (ast.Tuple, ast.List))
                    and len(tgt.elts) == len(stmt.value.elts)
                ):
                    new_elts = list(stmt.value.elts)
                    changed = False
                    for idx, elt in enumerate(tgt.elts):
                        if isinstance(elt, ast.Name) and elt.id in overrides and elt.id not in replaced:
                            replaced.add(elt.id)
                            new_elts[idx] = ast.parse(repr(overrides[elt.id]), mode="eval").body
                            changed = True
                    if changed:
                        new_val = (
                            ast.Tuple(elts=new_elts, ctx=ast.Load())
                            if isinstance(stmt.value, ast.Tuple)
                            else ast.List(elts=new_elts, ctx=ast.Load())
                        )
                        ns = ast.Assign(targets=[tgt], value=new_val)
                        ast.copy_location(ns, stmt)
                        new_body.append(ns)
                        continue
            if (
                isinstance(stmt, ast.AnnAssign)
                and isinstance(stmt.target, ast.Name)
                and stmt.target.id in overrides
                and stmt.target.id not in replaced
            ):
                nm = stmt.target.id
                replaced.add(nm)
                ns = ast.Assign(
                    targets=[ast.Name(id=nm, ctx=ast.Store())],
                    value=ast.parse(repr(overrides[nm]), mode="eval").body,
                )
                ast.copy_location(ns, stmt)
                new_body.append(ns)
                continue
            new_body.append(stmt)
        mod.body = new_body
        ast.fix_missing_locations(mod)
        return mod, replaced

    def _run_override_sandbox(tree, overrides=None, step_limit=50000):
        if overrides:
            mod, replaced = _rewrite_overrides(tree, overrides)
            if replaced != set(overrides):
                return False, {}, "", "缺少題目初始變數宣告，請保留原本的初始變數"
        else:
            mod = copy.deepcopy(tree)
        buf = io.StringIO()
        steps = [0]

        def _tracer(frame, event, arg):
            if event == "line":
                steps[0] += 1
                if steps[0] > step_limit:
                    raise RuntimeError("程式執行步數超過上限（可能陷入無窮迴圈）")
            return _tracer

        old_stdout = sys.stdout
        old_trace = sys.gettrace()
        ns = {"__name__": "__main__"}
        sys.stdout = buf
        try:
            code_obj = compile(mod, "<student>", "exec")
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

    def _run_io_sandbox(tree, stdin_lines, step_limit=50000):
        lines_list = list(stdin_lines)
        it = iter(lines_list)
        buf = io.StringIO()

        def _fake_input(prompt=""):
            try:
                return next(it)
            except StopIteration:
                raise EOFError("輸入行數不足")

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
        ns = {"__name__": "__main__", "input": _fake_input}
        sys.stdout = buf
        sys.stdin = io.StringIO("\n".join(lines_list) + "\n")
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

    def _nonempty_lines(out):
        return [ln.strip() for ln in out.splitlines() if ln.strip()]

    def _check_io_cases(tree, cases, label=""):
        for inp, exp_lines in cases:
            ok, _ns, out, err = _run_io_sandbox(tree, inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            got = _nonempty_lines(out)
            if got != exp_lines:
                return False, f"{label}輸入 {inp} 時預期輸出 {exp_lines!r}，實際為 {got!r}"
        return True, "全部測資通過！"

    ALL_TAGS = [
        "雙重違規防呆檢查",
        "雙重超標警示器",
        "雙重未滿額門檻防護",
        "笛摩根第一定律代數改寫",
        "笛摩根第一定律雙式驗證",
        "笛摩根定律化簡實戰",
        "笛摩根第二定律代數改寫",
        "笛摩根第二定律雙式比對",
        "排除兩端極值區間檢驗",
        "消除 not 的正向改寫",
        "門檻反轉判定",
        "雙運算子對偶反轉消去",
        "數值不在 (10, 50) 開區間內的判定改寫",
        "體溫異常警示判別",
        "笛卡兒平面非第四象限判定",
    ]

    def _chk_demo(vars_req, label):
        c = _find_demo_cell(lambda x: set(vars_req) <= x["top_names"])
        if c is None:
            return False, f"請執行 {label} 範例儲存格"
        ok, _ns, _o, err = _run_override_sandbox(c["tree"])
        if not ok:
            return False, f"範例執行錯誤：{err}"
        return True, f"{label} 範例執行成功！"

    def _chk_541_fill(g):
        c = _find_work_cell(ALL_TAGS[0], lambda x: {"stbl_vltn", "tr_vltn", "can_race"} <= x["top_names"])
        if c is None:
            return False, "請完成 5-4-1 填空題（填入 not 與 and）"
        for ov, exp in [(None, True), ({"stbl_vltn": False, "tr_vltn": True}, True), ({"stbl_vltn": True, "tr_vltn": False}, True), ({"stbl_vltn": False, "tr_vltn": False}, True), ({"stbl_vltn": True, "tr_vltn": True}, False)]:
            ok, ns, _o, err = _run_override_sandbox(c["tree"], ov)
            if not ok or ns.get("can_race") is not exp:
                return False, f"當 {ov or '預設值'} 時預期 can_race={exp}"
        return True, "雙重違規防呆檢查正確！"

    def _chk_541_prac(g):
        c = _find_work_cell(ALL_TAGS[1], lambda x: _has_call(x["tree"], "split") and "100" in x["unparsed"] and "50" in x["unparsed"])
        if c is None:
            return False, "請完成 5-4-1 練習題（not (temperature >= 100 and press >= 50)）"
        return _check_io_cases(c["tree"], [(["120 40"], ["True"]), (["105 55"], ["False"]), (["100 50"], ["False"]), (["99 50"], ["True"])])

    def _chk_541_chal(g):
        c = _find_work_cell(ALL_TAGS[2], lambda x: _has_call(x["tree"], "split") and "500" in x["unparsed"])
        if c is None:
            return False, "請完成 5-4-1 挑戰題（not (satisfaction < 3 and amount < 500)）"
        return _check_io_cases(c["tree"], [(["2 400"], ["False"]), (["3 400"], ["True"]), (["2 500"], ["True"]), (["5 1000"], ["True"])])

    def _chk_542_fill(g):
        c = _find_work_cell(ALL_TAGS[3], lambda x: {"has_key", "has_pssw", "right_side"} <= x["top_names"])
        if c is None:
            return False, "請完成 5-4-2 填空題（填入 not、or、not 完成 right_side）"
        live = _prune_dead_tree(c["tree"])
        node = _assign_node_of(live, "right_side")
        if not (_has_ast_type(node, ast.Or) and _has_ast_type(node, ast.Not)) or _has_ast_type(node, ast.And):
            return False, "right_side 請使用笛摩根第一定律改寫：(not has_key) or (not has_pssw)（不可殘留 and）"
        for ov, exp in [(None, True), ({"has_key": True, "has_pssw": False}, True), ({"has_key": False, "has_pssw": True}, True), ({"has_key": True, "has_pssw": True}, False), ({"has_key": False, "has_pssw": False}, True)]:
            ok, ns, _o, err = _run_override_sandbox(c["tree"], ov)
            if not ok or ns.get("right_side") is not exp:
                return False, f"當 {ov or '預設值'} 時預期 right_side={exp}"
        return True, "笛摩根第一定律改寫正確！"

    def _chk_542_prac(g):
        c = _find_work_cell(ALL_TAGS[4], lambda x: _has_call(x["tree"], "split") and _has_ast_type(x["tree"], ast.And) and _has_ast_type(x["tree"], ast.Or))
        if c is None:
            return False, "請完成 5-4-2 練習題（同時計算並輸出左式 not (A and B) 與右式 (not A) or (not B)）"
        live = _prune_dead_tree(c["tree"])
        ok_d, msg_d = _check_dual_demorgan_print(live)
        if not ok_d:
            return False, msg_d
        return _check_io_cases(c["tree"], [(["3 -5"], ["True True"]), (["4 6"], ["False False"]), (["0 0"], ["False False"]), (["-1 -2"], ["True True"])])

    def _chk_542_chal(g):
        c = _find_work_cell(ALL_TAGS[5], lambda x: _has_call(x["tree"], "input") and "or" in x["unparsed"])
        if c is None:
            return False, "請完成 5-4-2 挑戰題（化簡為 num % 2 != 0 or num % 3 != 0）"
        if _has_ast_type(c["tree"], ast.Not):
            return False, "請使用笛摩根定律消去 not，改寫為不含 not 的形式！"
        return _check_io_cases(c["tree"], [(["6"], ["False"]), (["12"], ["False"]), (["4"], ["True"]), (["9"], ["True"]), (["5"], ["True"])])

    def _chk_543_fill(g):
        c = _find_work_cell(ALL_TAGS[6], lambda x: {"is_rainy", "is_snowy", "rght_sd"} <= x["top_names"])
        if c is None:
            return False, "請完成 5-4-3 填空題（填入 not、and、not 完成 rght_sd）"
        live = _prune_dead_tree(c["tree"])
        node = _assign_node_of(live, "rght_sd")
        if not (_has_ast_type(node, ast.And) and _has_ast_type(node, ast.Not)) or _has_ast_type(node, ast.Or):
            return False, "rght_sd 請使用笛摩根第二定律改寫：(not is_rainy) and (not is_snowy)（不可殘留 or）"
        for ov, exp in [(None, True), ({"is_rainy": False, "is_snowy": False}, True), ({"is_rainy": True, "is_snowy": False}, False), ({"is_rainy": False, "is_snowy": True}, False), ({"is_rainy": True, "is_snowy": True}, False)]:
            ok, ns, _o, err = _run_override_sandbox(c["tree"], ov)
            if not ok or ns.get("rght_sd") is not exp:
                return False, f"當 {ov or '預設值'} 時預期 rght_sd={exp}"
        return True, "笛摩根第二定律改寫正確！"

    def _chk_543_prac(g):
        c = _find_work_cell(ALL_TAGS[7], lambda x: _has_call(x["tree"], "split") and _has_ast_type(x["tree"], ast.Or) and _has_ast_type(x["tree"], ast.And))
        if c is None:
            return False, "請完成 5-4-3 練習題（同時計算並輸出左式 not (A or B) 與右式 (not A) and (not B)）"
        live = _prune_dead_tree(c["tree"])
        ok_d, msg_d = _check_dual_demorgan_print(live)
        if not ok_d:
            return False, msg_d
        return _check_io_cases(c["tree"], [(["5 8"], ["True True"]), (["0 8"], ["False False"]), (["5 0"], ["False False"]), (["0 0"], ["False False"])])

    def _chk_543_chal(g):
        c = _find_work_cell(ALL_TAGS[8], lambda x: _has_call(x["tree"], "input") and "100" in x["unparsed"])
        if c is None:
            return False, "請完成 5-4-3 挑戰題（化簡為 sensor_val <= 100 and sensor_val >= 0 或 0 <= sensor_val <= 100）"
        if _has_ast_type(c["tree"], ast.Not):
            return False, "請消去 not，改寫為正向區間判斷式！"
        return _check_io_cases(c["tree"], [(["0"], ["True"]), (["100"], ["True"]), (["50"], ["True"]), (["-1"], ["False"]), (["101"], ["False"])])

    def _chk_544_fill(g):
        c = _find_work_cell(ALL_TAGS[9], lambda x: {"sc054", "pssn_pstv"} <= x["top_names"])
        if c is None:
            return False, "請完成 5-4-4 填空題（填入 >= 消除 not）"
        node = _assign_node_of(c["tree"], "pssn_pstv")
        if _has_ast_type(node, ast.Not):
            return False, "pssn_pstv 請消除 not，改寫為 sc054 >= 60！"
        for ov, exp in [(None, True), ({"sc054": 59}, False), ({"sc054": 60}, True), ({"sc054": 61}, True)]:
            ok, ns, _o, err = _run_override_sandbox(c["tree"], ov)
            if not ok or ns.get("pssn_pstv") is not exp:
                return False, f"當 {ov or '預設值'} 時預期 pssn_pstv={exp}"
        return True, "對偶反轉消去 not 正確！"

    def _chk_544_prac(g):
        c = _find_work_cell(ALL_TAGS[10], lambda x: _has_call(x["tree"], "input") and "18" in x["unparsed"])
        if c is None:
            return False, "請完成 5-4-4 練習題（改寫為 age < 18）"
        if _has_ast_type(c["tree"], ast.Not):
            return False, "請消去 not，直接改寫為 age < 18！"
        return _check_io_cases(c["tree"], [(["17"], ["True"]), (["18"], ["False"]), (["20"], ["False"])])

    def _chk_544_chal(g):
        c = _find_work_cell(ALL_TAGS[11], lambda x: _has_call(x["tree"], "split") and "==" in x["unparsed"])
        if c is None:
            return False, "請完成 5-4-4 挑戰題（消去 not 改寫為 item_a == item_b）"
        if _has_ast_type(c["tree"], ast.Not):
            return False, "請消去 not，直接改寫為 item_a == item_b！"
        return _check_io_cases(c["tree"], [(["5 5"], ["True"]), (["5 6"], ["False"]), (["0 0"], ["True"])])

    def _chk_545_fill(g):
        c = _find_work_cell(ALL_TAGS[12], lambda x: {"test_val", "smpl_expr"} <= x["top_names"])
        if c is None:
            return False, "請完成 5-4-5 填空題（填入 <=、or、>=）"
        node = _assign_node_of(c["tree"], "smpl_expr")
        if _has_ast_type(node, ast.Not) or not _has_ast_type(node, ast.Or):
            return False, "smpl_expr 請消去 not 並使用 or 改寫為 (test_val <= 10) or (test_val >= 50)"
        for ov, exp in [(None, True), ({"test_val": 5}, True), ({"test_val": 10}, True), ({"test_val": 11}, False), ({"test_val": 49}, False), ({"test_val": 50}, True), ({"test_val": 55}, True)]:
            ok, ns, _o, err = _run_override_sandbox(c["tree"], ov)
            if not ok or ns.get("smpl_expr") is not exp:
                return False, f"當 {ov or '預設值'} 時預期 smpl_expr={exp}"
        return True, "開區間外部化簡正確！"

    def _chk_545_prac(g):
        c = _find_work_cell(ALL_TAGS[13], lambda x: _has_call(x["tree"], "input") and "36" in x["unparsed"] and "37.4" in x["unparsed"])
        if c is None:
            return False, "請完成 5-4-5 練習題（化簡為 body_temp < 36.0 or body_temp > 37.4）"
        if _has_ast_type(c["tree"], ast.Not):
            return False, "請消去 not，改寫為 body_temp < 36.0 or body_temp > 37.4！"
        return _check_io_cases(c["tree"], [(["38.2"], ["True"]), (["36.5"], ["False"]), (["36.0"], ["False"]), (["37.4"], ["False"]), (["35.9"], ["True"]), (["37.5"], ["True"])])

    def _chk_545_chal(g):
        c = _find_work_cell(ALL_TAGS[14], lambda x: _has_call(x["tree"], "split") and "or" in x["unparsed"])
        if c is None:
            return False, "請完成 5-4-5 挑戰題（化簡為 pt_x <= 0 or pt_y >= 0）"
        if _has_ast_type(c["tree"], ast.Not):
            return False, "請消去 not，改寫為 pt_x <= 0 or pt_y >= 0！"
        return _check_io_cases(c["tree"], [(["5 -3"], ["False"]), (["0 -3"], ["True"]), (["5 0"], ["True"]), (["-2 -3"], ["True"]), (["3 4"], ["True"])])

    test_cases = [
        ("5-4-1", "範例題", "範例：not (A and B) 口語陷阱", 5, ("demo_nbth", "demo_wrng"), lambda g: _chk_demo(("demo_nbth", "demo_wrng"), "5-4-1")),
        ("5-4-1", "填空題", "雙重違規防呆檢查", 5, ("can_race",), _chk_541_fill),
        ("5-4-1", "練習題", "機械雙重超標警示器", 5, ("temperature", "press"), _chk_541_prac),
        ("5-4-1", "挑戰題", "雙重未滿額門檻防護", 5, ("satisfaction", "amount"), _chk_541_chal),

        ("5-4-2", "範例題", "範例：笛摩根第一定律驗證", 5, ("demo_lft", "demo_right", "demo_rleft"), lambda g: _chk_demo(("demo_lft", "demo_right", "demo_rleft"), "5-4-2")),
        ("5-4-2", "填空題", "笛摩根第一定律代數改寫", 5, ("right_side",), _chk_542_fill),
        ("5-4-2", "練習題", "笛摩根第一定律雙式驗證", 5, ("num1", "num2"), _chk_542_prac),
        ("5-4-2", "挑戰題", "笛摩根定律化簡實戰", 5, ("num",), _chk_542_chal),

        ("5-4-3", "範例題", "範例：笛摩根第二定律驗證", 5, ("demo_l054", "demo_rght", "demo_sleft"), lambda g: _chk_demo(("demo_l054", "demo_rght", "demo_sleft"), "5-4-3")),
        ("5-4-3", "填空題", "笛摩根第二定律代數改寫", 5, ("rght_sd",), _chk_543_fill),
        ("5-4-3", "練習題", "笛摩根第二定律雙式比對", 5, ("val_x", "val_y"), _chk_543_prac),
        ("5-4-3", "挑戰題", "排除兩端極值區間檢驗", 5, ("sensor_val",), _chk_543_chal),

        ("5-4-4", "範例題", "範例：比較運算子對偶反轉", 5, ("demo_a054", "demo_b054"), lambda g: _chk_demo(("demo_a054", "demo_b054"), "5-4-4")),
        ("5-4-4", "填空題", "消除 not 的正向及格改寫", 5, ("pssn_pstv",), _chk_544_fill),
        ("5-4-4", "練習題", "未成年門檻對偶反轉", 5, ("age",), _chk_544_prac),
        ("5-4-4", "挑戰題", "雙運算子對偶反轉消去 not", 5, ("item_a", "item_b"), _chk_544_chal),

        ("5-4-5", "範例題", "範例：複合條件笛摩根化簡", 5, ("demo_r054", "demo_simp"), lambda g: _chk_demo(("demo_r054", "demo_simp"), "5-4-5")),
        ("5-4-5", "填空題", "開區間外部化簡以 or 串接", 5, ("smpl_expr",), _chk_545_fill),
        ("5-4-5", "練習題", "體溫異常警示化簡判別", 5, ("body_temp",), _chk_545_prac),
        ("5-4-5", "挑戰題", "笛卡兒平面非第四象限判定", 5, ("pt_x", "pt_y"), _chk_545_chal),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通笛摩根定律與對偶邏輯化簡，考場零 WA！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，邏輯改寫觀念清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 5-4：笛摩根定律的邏輯改寫 —— 自動評分報告")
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
        "unit": "5-4",
        "unit_title": "笛摩根定律的邏輯改寫",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_5_4.py",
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
auto_grade_unit_5_4()

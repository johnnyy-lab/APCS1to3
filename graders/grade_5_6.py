# ==============================================================================
# 🧪 《PythAPCS123》單元 5-6：巢狀條件、複合邏輯與短路求值 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_5_6.py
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
NOTEBOOK_FILE = "PythAPCS123_5-6_nested_if_and_short_circuit.ipynb"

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



def auto_grade_unit_5_6(env=None):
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

    def _count_call(tree, name):
        cnt = 0
        for n in ast.walk(tree):
            if isinstance(n, ast.Call):
                if isinstance(n.func, ast.Name) and n.func.id == name:
                    cnt += 1
                elif isinstance(n.func, ast.Attribute) and n.func.attr == name:
                    cnt += 1
        return cnt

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

    def _has_if_else(tree):
        return any(isinstance(n, ast.If) and len(n.orelse) > 0 for n in ast.walk(tree))

    def _has_elif(tree):
        return any(
            isinstance(n, ast.If) and len(n.orelse) == 1 and isinstance(n.orelse[0], ast.If)
            for n in ast.walk(tree)
        )

    def _has_nested_if(tree):
        for n in ast.walk(tree):
            if isinstance(n, ast.If):
                for stmt in n.body:
                    if any(isinstance(sub, ast.If) for sub in ast.walk(stmt)):
                        return True
        return False

    def _count_if(tree):
        return sum(1 for n in ast.walk(tree) if isinstance(n, ast.If))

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

    ALL_TAGS = (
        "# 遊樂設施搭乘資格雙重檢驗：",
        "# 帳號密碼雙重登入安全審查：",
        "# 座標象限分類巢狀版：",
        "# 扁平化重構：",
        "# 週末特惠資格檢驗：",
        "# 三角形三邊均為正數且滿足大於第三邊：",
        "# 整除防零檢查器：",
        "# 安全除法比值檢驗：",
        "# 平均分計算前之防零安全網：",
        "# 預設免死金牌短路防呆：",
        "# 特權與積分雙軌通關：",
        "# 特例零值免除檢驗：",
        "# 開根號前之非負防禦：",
        "# APCS 兩數相除整除性安全檢定：",
        "# 梯形面積計算防呆安全審查：",
    )

    def _chk_561_demo():
        c = _find_demo_cell(lambda x: "demo_dm_x" in x["top_names"] and "demo_dm_y" in x["top_names"])
        if c is None:
            return False, "請執行 5-6-1 範例格（含 demo_dm_x 與 demo_dm_y）"
        ok, _ns, out, err = _run_override_sandbox(c["tree"])
        if not ok:
            return False, f"範例格執行錯誤：{err}"
        if "10" in out and "7" in out:
            return True, "5-6-1 範例已執行通過！"
        return False, "範例執行輸出不符預期"

    def _chk_561_fill():
        c = _find_work_cell(
            "# 遊樂設施搭乘資格雙重檢驗：",
            lambda x: "age" in x["top_names"] and "h056" in x["top_names"] and _has_nested_if(x["tree"]),
        )
        if c is None:
            return False, "尚未找到 5-6-1 填空題作答（請保留 age、h056 並完成巢狀 if-else）"
        if not _has_nested_if(_prune_dead_tree(c["tree"])):
            return False, "請在內層填入 if 與 else 完成巢狀結構"
        ok, _ns, out, err = _run_override_sandbox(c["tree"])
        if not ok or _nonempty_lines(out) != ["TOO SHORT"]:
            return False, f"原測資 age=12, h056=135 應輸出 ['TOO SHORT']（目前：{_nonempty_lines(out) if ok else err}）"
        for ov, exp in (
            ({"age": 10, "h056": 140}, ["CAN RIDE"]),
            ({"age": 10, "h056": 139}, ["TOO SHORT"]),
            ({"age": 9, "h056": 150}, ["TOO YOUNG"]),
            ({"age": 9, "h056": 120}, ["TOO YOUNG"]),
        ):
            ok, _ns, out, err = _run_override_sandbox(c["tree"], ov)
            if not ok or _nonempty_lines(out) != exp:
                return False, f"覆寫 {ov} 應輸出 {exp}（目前：{_nonempty_lines(out) if ok else err}）"
        return True, "5-6-1 填空通過！"

    def _chk_561_prac():
        c = _find_work_cell(
            "# 帳號密碼雙重登入安全審查：",
            lambda x: _has_call(x["tree"], "input") and "LOGIN SUCCESS" in x["unparsed"] and "WRONG ACCOUNT" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-6-1 練習題作答（帳號密碼雙重登入安全審查）"
        if not _has_nested_if(_prune_dead_tree(c["tree"])):
            return False, "請依題意使用巢狀 if 檢驗帳號與密碼"
        return _check_io_cases(c["tree"], [
            (["admin", "1234"], ["LOGIN SUCCESS"]),
            (["admin", "9999"], ["WRONG PASSWORD"]),
            (["guest", "1234"], ["WRONG ACCOUNT"]),
            (["guest", "0000"], ["WRONG ACCOUNT"]),
        ])

    def _chk_561_chal():
        c = _find_work_cell(
            "# 座標象限分類巢狀版：",
            lambda x: _has_call(x["tree"], "input") and "Q1" in x["unparsed"] and "Q4" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-6-1 挑戰題作答（座標象限分類巢狀版）"
        if not _has_nested_if(_prune_dead_tree(c["tree"])):
            return False, "請依題意使用巢狀 if-else 判斷四個象限"
        return _check_io_cases(c["tree"], [
            (["3 5"], ["Q1"]),
            (["-3 5"], ["Q2"]),
            (["-3 -5"], ["Q3"]),
            (["3 -5"], ["Q4"]),
        ])

    def _chk_562_demo():
        c = _find_demo_cell(lambda x: "demo_sc056" in x["top_names"] and "demo_att" in x["top_names"])
        if c is None:
            return False, "請執行 5-6-2 範例格（含 demo_sc056 與 demo_att）"
        ok, _ns, out, err = _run_override_sandbox(c["tree"])
        if not ok:
            return False, f"範例格執行錯誤：{err}"
        if "巢狀判定" in out and "扁平判定" in out:
            return True, "5-6-2 範例已執行通過！"
        return False, "範例執行輸出不符預期"

    def _chk_562_fill():
        c = _find_work_cell(
            "# 扁平化重構：",
            lambda x: "val1" in x["top_names"] and "val2" in x["top_names"] and _has_ast_type(x["tree"], ast.And),
        )
        if c is None:
            return False, "尚未找到 5-6-2 填空題作答（請保留 val1、val2 並填入 and）"
        live = _prune_dead_tree(c["tree"])
        if _has_nested_if(live) or not any(isinstance(n, ast.If) and _has_ast_type(n.test, ast.And) for n in ast.walk(live)):
            return False, "請使用單層 if 與 and 運算子將條件扁平化（勿保留巢狀 if）"
        ok, _ns, out, err = _run_override_sandbox(c["tree"])
        if not ok or _nonempty_lines(out) != ["POSITIVE"]:
            return False, f"原測資 val1=10, val2=20 應輸出 ['POSITIVE']（目前：{_nonempty_lines(out) if ok else err}）"
        for ov, exp in (
            ({"val1": 10, "val2": 0}, []),
            ({"val1": 0, "val2": 20}, []),
            ({"val1": -5, "val2": 5}, []),
            ({"val1": 1, "val2": 1}, ["POSITIVE"]),
        ):
            ok, _ns, out, err = _run_override_sandbox(c["tree"], ov)
            if not ok or _nonempty_lines(out) != exp:
                return False, f"覆寫 {ov} 應輸出 {exp}（目前：{_nonempty_lines(out) if ok else err}）"
        return True, "5-6-2 填空通過！"

    def _chk_562_prac():
        c = _find_work_cell(
            "# 週末特惠資格檢驗：",
            lambda x: _has_call(x["tree"], "input") and "DISCOUNT AVAILABLE" in x["unparsed"] and "NO DISCOUNT" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-6-2 練習題作答（週末特惠資格檢驗）"
        return _check_io_cases(c["tree"], [
            (["6 1200"], ["DISCOUNT AVAILABLE"]),
            (["7 1000"], ["DISCOUNT AVAILABLE"]),
            (["6 999"], ["NO DISCOUNT"]),
            (["3 1500"], ["NO DISCOUNT"]),
            (["5 2000"], ["NO DISCOUNT"]),
            (["7 0"], ["NO DISCOUNT"]),
        ])

    def _chk_562_chal():
        c = _find_work_cell(
            "# 三角形三邊均為正數且滿足大於第三邊：",
            lambda x: _has_call(x["tree"], "input") and "VALID" in x["unparsed"] and "INVALID" in x["unparsed"] and "120" not in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-6-2 挑戰題作答（三角形判定）"
        return _check_io_cases(c["tree"], [
            (["3 4 5"], ["VALID"]),
            (["5 5 5"], ["VALID"]),
            (["1 2 3"], ["INVALID"]),
            (["3 1 2"], ["INVALID"]),
            (["2 3 1"], ["INVALID"]),
            (["10 2 3"], ["INVALID"]),
            (["0 4 5"], ["INVALID"]),
            (["-3 4 5"], ["INVALID"]),
        ])

    def _chk_563_demo():
        c = _find_demo_cell(lambda x: "demo_a056" in x["top_names"] and "demo_ratio" in x["top_names"])
        if c is None:
            return False, "請執行 5-6-3 範例格（含 demo_a056 與 demo_ratio）"
        ok, ns, _out, err = _run_override_sandbox(c["tree"])
        if not ok:
            return False, f"範例格執行錯誤：{err}"
        if ns.get("demo_ratio") is False and ns.get("demo_rt2") is True:
            return True, "5-6-3 範例已執行通過！"
        return False, "範例執行結果不符預期"

    def _chk_563_fill():
        c = _find_work_cell(
            "# 整除防零檢查器：",
            lambda x: "val_n" in x["top_names"] and "divisor" in x["top_names"] and "dvsb" in x["top_names"],
        )
        if c is None:
            return False, "尚未找到 5-6-3 填空題作答（請保留 val_n、divisor、dvsb）"
        live = _prune_dead_tree(c["tree"])
        rhs = _assign_node_of(live, "dvsb")
        if not _has_ast_type(rhs, ast.And) or _has_ast_type(rhs, ast.IfExp) or any(
            isinstance(v, ast.Constant) for n in ast.walk(rhs) if isinstance(n, ast.BoolOp) and isinstance(n.op, ast.And) for v in n.values
        ):
            return False, "dvsb 的運算式需直接使用 and 短路保護（divisor != 0 and ...），勿用三元式或常數"
        ok, ns, _out, err = _run_override_sandbox(c["tree"])
        if not ok or ns.get("dvsb") is not False:
            return False, f"原測資 val_n=24, divisor=0 應不崩潰且 dvsb=False（目前：{ns.get('dvsb') if ok else err}）"
        for ov, exp in (
            ({"val_n": 24, "divisor": 6}, True),
            ({"val_n": 24, "divisor": 5}, False),
            ({"val_n": 0, "divisor": 5}, True),
            ({"val_n": 0, "divisor": 0}, False),
        ):
            ok, ns, _out, err = _run_override_sandbox(c["tree"], ov)
            if not ok or ns.get("dvsb") is not exp:
                return False, f"覆寫 {ov} 時 dvsb 應為 {exp}（目前：{ns.get('dvsb') if ok else err}）"
        return True, "5-6-3 填空通過！"

    def _chk_563_prac():
        c = _find_work_cell(
            "# 安全除法比值檢驗：",
            lambda x: _has_call(x["tree"], "input") and "PASS" in x["unparsed"] and "FAIL" in x["unparsed"] and "CLASS PASS" not in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-6-3 練習題作答（安全除法比值檢驗）"
        return _check_io_cases(c["tree"], [
            (["50 10"], ["PASS"]),
            (["50 0"], ["FAIL"]),
            (["49 10"], ["FAIL"]),
            (["25 5"], ["PASS"]),
            (["0 0"], ["FAIL"]),
            (["-10 2"], ["FAIL"]),
            (["50 -10"], ["FAIL"]),
        ])

    def _chk_563_chal():
        c = _find_work_cell(
            "# 平均分計算前之防零安全網：",
            lambda x: _has_call(x["tree"], "input") and "CLASS PASS" in x["unparsed"] and "CLASS FAIL" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-6-3 挑戰題作答（平均分防零安全網）"
        return _check_io_cases(c["tree"], [
            (["600 10"], ["CLASS PASS"]),
            (["599 10"], ["CLASS FAIL"]),
            (["0 0"], ["CLASS FAIL"]),
            (["500 0"], ["CLASS FAIL"]),
            (["500 -5"], ["CLASS FAIL"]),
            (["60 1"], ["CLASS PASS"]),
        ])

    def _chk_564_demo():
        c = _find_demo_cell(lambda x: "demo_x056" in x["top_names"] and "demo_sf" in x["top_names"])
        if c is None:
            return False, "請執行 5-6-4 範例格（含 demo_x056 與 demo_sf）"
        ok, ns, _out, err = _run_override_sandbox(c["tree"])
        if not ok:
            return False, f"範例格執行錯誤：{err}"
        if ns.get("demo_sf") is True and ns.get("demo_enter") is True:
            return True, "5-6-4 範例已執行通過！"
        return False, "範例執行結果不符預期"

    def _chk_564_fill():
        c = _find_work_cell(
            "# 預設免死金牌短路防呆：",
            lambda x: "hasgodshld" in x["top_names"] and "hp056" in x["top_names"] and "is_alive" in x["top_names"],
        )
        if c is None:
            return False, "尚未找到 5-6-4 填空題作答（請保留 hasgodshld、hp056、is_alive）"
        live = _prune_dead_tree(c["tree"])
        rhs = _assign_node_of(live, "is_alive")
        if not _has_ast_type(rhs, ast.Or) or _has_ast_type(rhs, ast.IfExp) or any(
            isinstance(v, ast.Constant) for n in ast.walk(rhs) if isinstance(n, ast.BoolOp) and isinstance(n.op, ast.Or) for v in n.values
        ):
            return False, "is_alive 的運算式需直接使用 or 短路運算子，勿用三元式或常數"
        ok, ns, _out, err = _run_override_sandbox(c["tree"])
        if not ok or ns.get("is_alive") is not True:
            return False, f"原測資 hasgodshld=True, hp056=-50 時 is_alive 應為 True（目前：{ns.get('is_alive') if ok else err}）"
        for ov, exp in (
            ({"hasgodshld": False, "hp056": 10}, True),
            ({"hasgodshld": False, "hp056": 0}, False),
            ({"hasgodshld": False, "hp056": -50}, False),
            ({"hasgodshld": True, "hp056": 0}, True),
        ):
            ok, ns, _out, err = _run_override_sandbox(c["tree"], ov)
            if not ok or ns.get("is_alive") is not exp:
                return False, f"覆寫 {ov} 時 is_alive 應為 {exp}（目前：{ns.get('is_alive') if ok else err}）"
        return True, "5-6-4 填空通過！"

    def _chk_564_prac():
        c = _find_work_cell(
            "# 特權與積分雙軌通關：",
            lambda x: _has_call(x["tree"], "input") and "ENTRY APPROVED" in x["unparsed"] and "ENTRY DENIED" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-6-4 練習題作答（特權與積分雙軌通關）"
        return _check_io_cases(c["tree"], [
            (["1 100"], ["ENTRY APPROVED"]),
            (["1 0"], ["ENTRY APPROVED"]),
            (["0 500"], ["ENTRY APPROVED"]),
            (["0 499"], ["ENTRY DENIED"]),
            (["0 320"], ["ENTRY DENIED"]),
        ])

    def _chk_564_chal():
        c = _find_work_cell(
            "# 特例零值免除檢驗：",
            lambda x: _has_call(x["tree"], "input") and "120" in x["unparsed"] and "VALID" in x["unparsed"] and "INVALID" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-6-4 挑戰題作答（特例零值免除檢驗）"
        return _check_io_cases(c["tree"], [
            (["0"], ["VALID"]),
            (["1"], ["VALID"]),
            (["12"], ["VALID"]),
            (["120"], ["VALID"]),
            (["7"], ["INVALID"]),
            (["-10"], ["VALID"]),
            (["-7"], ["INVALID"]),
        ])

    def _chk_565_demo():
        c = _find_demo_cell(lambda x: "demo_cst" in x["top_names"] and "demo_cheap" in x["top_names"])
        if c is None:
            return False, "請執行 5-6-5 範例格（含 demo_cst 與 demo_cheap）"
        ok, ns, out, err = _run_override_sandbox(c["tree"])
        if not ok:
            return False, f"範例格執行錯誤：{err}"
        if ns.get("demo_cheap") is False and "警報" in out:
            return True, "5-6-5 範例已執行通過！"
        return False, "範例執行結果不符預期"

    def _chk_565_fill():
        c = _find_work_cell(
            "# 開根號前之非負防禦：",
            lambda x: "root_num" in x["top_names"] and _has_if_else(x["tree"]),
        )
        if c is None:
            return False, "尚未找到 5-6-5 填空題作答（請保留 root_num 並填入 if 與 else:）"
        if not _has_if_else(_prune_dead_tree(c["tree"])):
            return False, "請使用 if-else 做好非負防禦"
        ok, ns, out, err = _run_override_sandbox(c["tree"])
        if not ok or "root" in ns or "負" not in out:
            return False, f"原測資 root_num=-16 應不崩潰、不計算 root 並輸出負數提示（目前：{err or out.strip()}）"
        ok, ns, out, err = _run_override_sandbox(c["tree"], {"root_num": 16})
        if not ok or abs(ns.get("root", -1) - 4.0) >= 1e-6 or "4.0" not in out:
            return False, f"覆寫 root_num=16 時 root 應為 4.0 且輸出含 4.0（目前：{ns.get('root') if ok else err}）"
        ok, ns, _out, err = _run_override_sandbox(c["tree"], {"root_num": 0})
        if not ok or abs(ns.get("root", -1) - 0.0) >= 1e-6:
            return False, f"覆寫 root_num=0 時 root 應為 0.0（目前：{ns.get('root') if ok else err}）"
        return True, "5-6-5 填空通過！"

    def _chk_565_prac():
        c = _find_work_cell(
            "# APCS 兩數相除整除性安全檢定：",
            lambda x: _has_call(x["tree"], "input") and "DIVISION BY ZERO" in x["unparsed"] and "DIVISIBLE" in x["unparsed"] and "NOT DIVISIBLE" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-6-5 練習題作答（APCS 兩數相除整除性安全檢定）"
        return _check_io_cases(c["tree"], [
            (["20 5"], ["DIVISIBLE"]),
            (["20 3"], ["NOT DIVISIBLE"]),
            (["20 0"], ["DIVISION BY ZERO"]),
            (["0 5"], ["DIVISIBLE"]),
            (["0 0"], ["DIVISION BY ZERO"]),
        ])

    def _chk_565_chal():
        c = _find_work_cell(
            "# 梯形面積計算防呆安全審查：",
            lambda x: _has_call(x["tree"], "input") and "INVALID SHAPE" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-6-5 挑戰題作答（梯形面積計算防呆安全審查）"
        return _check_io_cases(c["tree"], [
            (["4 6 5"], ["25"]),
            (["3 5 4"], ["16"]),
            (["3 4 5"], ["17"]),
            (["0 6 5"], ["INVALID SHAPE"]),
            (["4 0 5"], ["INVALID SHAPE"]),
            (["4 6 0"], ["INVALID SHAPE"]),
            (["-2 6 5"], ["INVALID SHAPE"]),
        ])

    test_cases = [
        ("5-6-1", "範例題", "巢狀 if 範例展示", 5, _chk_561_demo, "請執行 5-6-1 範例格", ("demo_dm_x",)),
        ("5-6-1", "填空題", "遊樂設施雙重檢驗", 5, _chk_561_fill, "內層填入 if 與 else", ("h056",)),
        ("5-6-1", "練習題", "帳號密碼雙重登入審查", 5, _chk_561_prac, "使用巢狀 if 檢查帳號與密碼", ()),
        ("5-6-1", "挑戰題", "座標象限分類巢狀版", 5, _chk_561_chal, "使用巢狀 if-else 判斷 Q1~Q4", ()),
        ("5-6-2", "範例題", "巢狀與扁平化 and 範例", 5, _chk_562_demo, "請執行 5-6-2 範例格", ("demo_sc056",)),
        ("5-6-2", "填空題", "扁平化重構 and", 5, _chk_562_fill, "填入 and 合併雙層 if", ("val1",)),
        ("5-6-2", "練習題", "週末特惠資格檢驗", 5, _chk_562_prac, "(day==6 or day==7) and amount>=1000", ()),
        ("5-6-2", "挑戰題", "三角形三邊合法性判定", 5, _chk_562_chal, "三邊皆正且任兩邊和大於第三邊", ()),
        ("5-6-3", "範例題", "and 短路求值防除零範例", 5, _chk_563_demo, "請執行 5-6-3 範例格", ("demo_ratio",)),
        ("5-6-3", "填空題", "整除防零檢查器", 5, _chk_563_fill, "填入 divisor != 0 與 and", ("dvsb",)),
        ("5-6-3", "練習題", "安全除法比值檢驗", 5, _chk_563_prac, "divisor != 0 and num // divisor >= 5", ()),
        ("5-6-3", "挑戰題", "平均分防零安全網", 5, _chk_563_chal, "students > 0 and total_score // students >= 60", ()),
        ("5-6-4", "範例題", "or 短路防禦範例", 5, _chk_564_demo, "請執行 5-6-4 範例格", ("demo_sf",)),
        ("5-6-4", "填空題", "預設免死金牌短路防呆", 5, _chk_564_fill, "填入 or 運算子", ("is_alive",)),
        ("5-6-4", "練習題", "特權與積分雙軌通關", 5, _chk_564_prac, "has_vip == 1 or points >= 500", ()),
        ("5-6-4", "挑戰題", "特例零值免除檢驗", 5, _chk_564_chal, "k == 0 or 120 % k == 0", ()),
        ("5-6-5", "範例題", "邊界雙重防線範例", 5, _chk_565_demo, "請執行 5-6-5 範例格", ("demo_cheap",)),
        ("5-6-5", "填空題", "開根號前之非負防禦", 5, _chk_565_fill, "填入 if 與 else 完成非負防線", ("root_num",)),
        ("5-6-5", "練習題", "APCS 兩數相除整除安全檢定", 5, _chk_565_prac, "先判 num_b == 0 再判整除", ()),
        ("5-6-5", "挑戰題", "梯形面積計算防呆審查", 5, _chk_565_chal, "三者皆 > 0 印面積，否則 INVALID SHAPE", ()),
    ]

    pass_count = 0
    item_results = []
    item_outputs = []

    for uid, qtype, name, pts, fn, hint, watch in test_cases:
        ok, msg = fn()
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通巢狀條件、複合邏輯與短路防禦，考場零 WA！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，短路求值觀念清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 5-6：巢狀條件、複合邏輯與短路求值 —— 自動評分報告")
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
        "unit": "5-6",
        "unit_title": "巢狀條件、複合邏輯與短路求值",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_5_6.py",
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
auto_grade_unit_5_6()

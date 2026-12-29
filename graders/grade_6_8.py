# ==============================================================================
# 🧪 《PythAPCS123》單元 6-8：EOF 與串流輸入模式 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_6_8.py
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
NOTEBOOK_FILE = "PythAPCS123_2-1_numeric_types_int_and_float.ipynb"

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


def auto_grade_unit_6_8(env=None):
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

    def _has_comment(cell, marker):
        return marker in _comment_lines(cell["src"])

    def _is_tagged_other(cell, own_tag):
        cm = _comment_lines(cell["src"])
        return any(t != own_tag and t in cm for t in ALL_TAGS)

    def _find_by_tag_or_fallback(tag, fallback_pred):
        c = _latest_cell(cells, lambda c: _has_comment(c, tag))
        if c is not None:
            return c
        return _latest_cell(cells, lambda c: not _is_tagged_other(c, tag) and fallback_pred(c))

    def _str_literals(tree):
        return [
            n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
        ]

    def _has_str_lit(tree, token):
        return any(token in s for s in _str_literals(tree))

    def _has_node(tree, node_types):
        return any(isinstance(n, node_types) for n in ast.walk(tree))

    def _loop_depth(node):
        if isinstance(node, (ast.For, ast.While)):
            inner = 0
            for ch in ast.iter_child_nodes(node):
                d = _loop_depth(ch)
                if d > inner:
                    inner = d
            return 1 + inner
        best = 0
        for ch in ast.iter_child_nodes(node):
            d = _loop_depth(ch)
            if d > best:
                best = d
        return best

    def _has_while_true(tree):
        return any(
            isinstance(n, ast.While)
            and isinstance(n.test, ast.Constant)
            and n.test.value is True
            for n in ast.walk(tree)
        )

    def _has_mod_in_loop(tree, divisor=None):
        for loop in ast.walk(tree):
            if isinstance(loop, (ast.For, ast.While)):
                for n in ast.walk(loop):
                    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod):
                        if divisor is None:
                            return True
                        if isinstance(n.right, ast.Constant) and n.right.value == divisor:
                            return True
        return False

    def _has_accum_in_loop(tree, var_name):
        for loop in ast.walk(tree):
            if isinstance(loop, (ast.For, ast.While)):
                for n in ast.walk(loop):
                    if (
                        isinstance(n, ast.AugAssign)
                        and isinstance(n.op, ast.Add)
                        and isinstance(n.target, ast.Name)
                        and n.target.id == var_name
                    ):
                        return True
                    if isinstance(n, ast.Assign) and any(
                        isinstance(t, ast.Name) and t.id == var_name for t in n.targets
                    ):
                        if (
                            isinstance(n.value, ast.BinOp)
                            and isinstance(n.value.op, ast.Add)
                            and any(
                                isinstance(x, ast.Name) and x.id == var_name
                                for x in ast.walk(n.value)
                            )
                        ):
                            return True
        return False

    def _has_reset_in_outer_loop(tree, var_name, value):
        for loop in ast.walk(tree):
            if isinstance(loop, (ast.For, ast.While)):
                for stmt in loop.body:
                    if isinstance(stmt, ast.Assign) and any(
                        isinstance(t, ast.Name) and t.id == var_name for t in stmt.targets
                    ):
                        if isinstance(stmt.value, ast.Constant) and stmt.value.value == value:
                            return True
        return False

    def _has_update_in_loop(tree, var_name):
        for loop in ast.walk(tree):
            if isinstance(loop, (ast.For, ast.While)):
                for n in ast.walk(loop):
                    if isinstance(n, ast.Assign) and any(
                        isinstance(t, ast.Name) and t.id == var_name for t in n.targets
                    ):
                        return True
                    if isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name) and n.target.id == var_name:
                        return True
        return False

    def _has_neg_step_range(tree):
        for n in ast.walk(tree):
            if (
                isinstance(n, ast.Call)
                and isinstance(n.func, ast.Name)
                and n.func.id == "range"
                and len(n.args) == 3
            ):
                step = n.args[2]
                if isinstance(step, ast.UnaryOp) and isinstance(step.op, ast.USub) and isinstance(step.operand, ast.Constant):
                    if isinstance(step.operand.value, int) and step.operand.value > 0:
                        return True
                if isinstance(step, ast.Constant) and isinstance(step.value, int) and step.value < 0:
                    return True
        return False

    def _has_distinct_nested_for(tree, depth=2):
        def _dfs(node, names):
            if isinstance(node, ast.For) and isinstance(node.target, ast.Name):
                new_names = names + [node.target.id]
                if len(new_names) >= depth and len(set(new_names)) >= depth:
                    return True
                for ch in node.body:
                    if _dfs(ch, new_names):
                        return True
                return False
            for ch in ast.iter_child_nodes(node):
                if _dfs(ch, names):
                    return True
            return False
        return _dfs(tree, [])

    def _has_try_eoferror(tree):
        for n in ast.walk(tree):
            if isinstance(n, ast.Try):
                for h in n.handlers:
                    if h.type is None:
                        return True
                    if isinstance(h.type, ast.Name) and h.type.id == "EOFError":
                        return True
                    if isinstance(h.type, ast.Tuple) and any(
                        isinstance(e, ast.Name) and e.id == "EOFError" for e in h.type.elts
                    ):
                        return True
        return False

    def _has_call_name(tree, name):
        for n in ast.walk(tree):
            if isinstance(n, ast.Call):
                if isinstance(n.func, ast.Name) and n.func.id == name:
                    return True
                if isinstance(n.func, ast.Attribute) and n.func.attr == name:
                    return True
        return False

    def _run_sandbox(tree, stdin_text="", step_limit=50000):
        lines_iter = iter(stdin_text.splitlines())

        def _fake_input(prompt=""):
            try:
                return next(lines_iter)
            except StopIteration:
                raise EOFError("EOF when reading a line")

        steps = [0]
        def _tracer(frame, event, arg):
            if event == "line":
                steps[0] += 1
                if steps[0] > step_limit:
                    raise RuntimeError("Loop limit exceeded")
            return _tracer

        buf = io.StringIO()
        old_stdout = sys.stdout
        old_stdin = sys.stdin
        old_trace = sys.gettrace()
        ns = {"__name__": "__main__", "input": _fake_input}
        try:
            sys.stdout = buf
            sys.stdin = io.StringIO(stdin_text)
            sys.settrace(_tracer)
            exec(compile(tree, "<student>", "exec"), ns, ns)
            return True, buf.getvalue(), ns
        except Exception:
            return False, buf.getvalue(), ns
        finally:
            sys.settrace(old_trace)
            sys.stdout = old_stdout
            sys.stdin = old_stdin

    def _run_with_overrides(tree, overrides, stdin_text=""):
        t = copy.deepcopy(tree)
        replaced = set()
        new_body = []
        for stmt in t.body:
            if isinstance(stmt, ast.Assert):
                continue
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                tgt = stmt.targets[0]
                if isinstance(tgt, ast.Name) and tgt.id in overrides and tgt.id not in replaced:
                    nm = tgt.id
                    replaced.add(nm)
                    val_node = ast.parse(repr(overrides[nm]), mode="eval").body
                    new_stmt = ast.Assign(
                        targets=[ast.Name(id=nm, ctx=ast.Store())],
                        value=val_node,
                    )
                    ast.copy_location(new_stmt, stmt)
                    ast.fix_missing_locations(new_stmt)
                    new_body.append(new_stmt)
                    continue
                if isinstance(tgt, ast.Tuple) and isinstance(stmt.value, ast.Tuple) and len(tgt.elts) == len(stmt.value.elts):
                    new_vals = []
                    changed = False
                    for elt, val_elt in zip(tgt.elts, stmt.value.elts):
                        if isinstance(elt, ast.Name) and elt.id in overrides and elt.id not in replaced:
                            replaced.add(elt.id)
                            new_vals.append(ast.parse(repr(overrides[elt.id]), mode="eval").body)
                            changed = True
                        else:
                            new_vals.append(val_elt)
                    if changed:
                        new_stmt = ast.Assign(targets=[tgt], value=ast.Tuple(elts=new_vals, ctx=ast.Load()))
                        ast.copy_location(new_stmt, stmt)
                        ast.fix_missing_locations(new_stmt)
                        new_body.append(new_stmt)
                        continue
            new_body.append(stmt)
        t.body = new_body
        ast.fix_missing_locations(t)
        return _run_sandbox(t, stdin_text=stdin_text)

    def _demo_check(value_check, ok_msg, fail_msg):
        if value_check(env):
            return (True, ok_msg)
        return (False, fail_msg)

    ALL_TAGS = (
        "固定筆數加總",
        "哨兵值終止邏輯",
        "連續 N29 筆成績",
        "雙層固定筆數輸入架構",
        "哨兵終止與有效平均值",
        "曼哈頓距離加總",
        "串流資料末端偵測",
        "逐行整數讀取直至 EOF",
        "自然迭代計算偶數平方和",
        "單行多值自然迭代",
        "處理串流平方計算",
        "比大小極值更新",
        "串流即時全距",
        "串流及格率",
        "向量內積計算",
        "終極通關",
    )

    # --- 範例題 (8 題：4 + 7*3 = 25) ---
    def _chk_681_demo(g):
        return _demo_check(
            lambda e: _latest_cell(cells, lambda c: _has_str_lit(c["tree"], "三大輸入模式骨架速查"), include_demo=True) is not None,
            "範例 6-8-1 已執行！",
            "請先執行 6-8-1 的範例儲存格。",
        )
    def _chk_682_demo(g):
        return _demo_check(lambda e: e.get("demo_sim_n") == 3 and e.get("demo_ts068") == 600, "範例 6-8-2 已執行！", "請先執行 6-8-2 的範例儲存格。")
    def _chk_683_demo(g):
        return _demo_check(lambda e: e.get("demo_vcnt") == 3 and e.get("demo_tsum2") == 75, "範例 6-8-3 已執行！", "請先執行 6-8-3 的範例儲存格。")
    def _chk_684_demo(g):
        return _demo_check(
            lambda e: _latest_cell(cells, lambda c: _has_str_lit(c["tree"], "什麼是 EOF"), include_demo=True) is not None,
            "範例 6-8-4 已執行！",
            "請先執行 6-8-4 的範例儲存格。",
        )
    def _chk_685_demo(g):
        return _demo_check(
            lambda e: _latest_cell(cells, lambda c: _has_str_lit(c["tree"], "sys.stdin 自然走訪標準模板"), include_demo=True) is not None,
            "範例 6-8-5 已執行！",
            "請先執行 6-8-5 的範例儲存格。",
        )
    def _chk_686_demo(g):
        return _demo_check(
            lambda e: _latest_cell(cells, lambda c: _has_str_lit(c["tree"], "while True + try ... except EOFError"), include_demo=True) is not None,
            "範例 6-8-6 已執行！",
            "請先執行 6-8-6 的範例儲存格。",
        )
    def _chk_687_demo(g):
        return _demo_check(
            lambda e: e.get("demo_t068") == 198 and e.get("demo_c068") == 5 and e.get("demo_mval") == 99 and e.get("demo_a068") == 39,
            "範例 6-8-7 已執行！",
            "請先執行 6-8-7 的範例儲存格。",
        )
    def _chk_688_demo(g):
        return _demo_check(lambda e: e.get("demo_t") == 2 and e.get("demo_strong_count") == 0, "範例 6-8-8 已執行！", "請先執行 6-8-8 的範例儲存格。")

    # --- 填空題 ---
    def _chk_681_fill(g):
        c = _latest_cell(cells, lambda c: {"sim_line", "T", "tot_prcs"} <= c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None:
            return (False, "請在 6-8-1 填空題填入 sim_line 與 T！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"sim_line": "3"})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"sim_line": "5"})
        if ok1 and ns1.get("T") == 3 and ns1.get("tot_prcs") == 3 and ok2 and ns2.get("T") == 5 and ns2.get("tot_prcs") == 5:
            return (True, "預知筆數 T 與 for 迴圈雙測資通過！")
        return (False, "請確認 T 讀取自 sim_line 且迴圈走訪 T 次！")

    def _chk_682_fill(g):
        c = _latest_cell(cells, lambda c: {"N28", "cnt_ovr_50"} <= c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None:
            return (False, "請在 6-8-2 填空題使用底線 _ 與 range(N28) 走訪 N28 輪！")
        has_under_range = any(
            isinstance(n, ast.For)
            and isinstance(n.target, ast.Name) and n.target.id == "_"
            and isinstance(n.iter, ast.Call) and isinstance(n.iter.func, ast.Name) and n.iter.func.id == "range"
            and len(n.iter.args) == 1 and isinstance(n.iter.args[0], ast.Name) and n.iter.args[0].id == "N28"
            for n in ast.walk(c["tree"])
        )
        if not has_under_range:
            return (False, "請確認寫法為 for _ in range(N28):！")
        ok, _, _ = _run_with_overrides(c["tree"], {})
        if ok:
            return (True, "底線 _ 慣用法與 range(N28) 填寫正確！")
        return (False, "執行發生錯誤，請檢查語法！")

    def _chk_683_fill(g):
        c = _latest_cell(cells, lambda c: "cnt_ge_100" in c["top_names"] and _has_while_true(c["tree"]))
        def _is_neg1(n):
            return (isinstance(n, ast.Constant) and n.value == -1) or (
                isinstance(n, ast.UnaryOp)
                and isinstance(n.op, ast.USub)
                and isinstance(n.operand, ast.Constant)
                and n.operand.value == 1
            )
        has_cmp_neg1 = c is not None and any(
            isinstance(cmp, ast.Compare) and any(_is_neg1(x) for x in ast.walk(cmp))
            for cmp in ast.walk(c["tree"])
        )
        if c is None or not (_has_node(c["tree"], ast.Break) and has_cmp_neg1):
            return (False, "請在 6-8-3 填空題補齊 while True 與 chk_num == -1: break！")
        ok, _, _ = _run_with_overrides(c["tree"], {})
        if ok:
            return (True, "while True 永動迴圈與哨兵 -1 煞車語法填寫正確！")
        return (False, "請確認迴圈能在遇到 -1 時安全 break！")

    def _chk_684_fill(g):
        c = _latest_cell(cells, lambda c: {"wineofkey", "unxeofkey"} <= c["top_names"])
        if c is None:
            return (False, "請填入 Windows (Ctrl+Z) 與 Unix (Ctrl+D) 的 EOF 模擬快捷鍵！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        wk = str(ns.get("wineofkey", "")).lower()
        uk = str(ns.get("unxeofkey", "")).lower()
        if ok and "z" in wk and "d" in uk and ("ctrl" in wk) and ("ctrl" in uk):
            return (True, "EOF 系統快捷鍵觀念理解正確（Ctrl+Z / Ctrl+D）！")
        return (False, "請填入 Windows (Ctrl+Z) 與 Linux/Mac (Ctrl+D)！")

    def _chk_685_fill(g):
        def _is_stdin_for(tree):
            for n in ast.walk(tree):
                if isinstance(n, ast.For) and isinstance(n.iter, ast.Attribute) and n.iter.attr == "stdin":
                    if isinstance(n.iter.value, ast.Name) and n.iter.value.id == "sys":
                        return True
            return False
        c = _latest_cell(cells, lambda c: _is_stdin_for(c["tree"]))
        if c is None:
            return (False, "請在 6-8-5 填空題取消註解並填入 for line in sys.stdin:！")
        ok, out, _ = _run_with_overrides(c["tree"], {}, stdin_text="  APCS  \n  123  \n")
        if ok and "APCS" in out and "123" in out:
            return (True, "for line in sys.stdin 自然走訪語法與執行正確！")
        return (False, "請確認迴圈走訪 sys.stdin 並正確輸出每行內容！")

    def _chk_686_fill(g):
        c = _latest_cell(cells, lambda c: _has_while_true(c["tree"]) and _has_try_eoferror(c["tree"]) and _has_node(c["tree"], ast.Break))
        if c is None:
            return (False, "請在 6-8-6 填空題補齊 try 與 except EOFError 關鍵字！")
        ok, _, _ = _run_with_overrides(c["tree"], {})
        if ok:
            return (True, "try-except EOFError 例外攔截語法填寫正確！")
        return (False, "請確認程式能安全停機！")

    def _chk_687_fill(g):
        c = _latest_cell(cells, lambda c: "min_val068" in c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None:
            return (False, "請在 6-8-7 填空題完成 min_val068 的比對與更新！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("min_val068") == 7:
            return (True, "最小值即時比對更新 (7) 填寫正確！")
        return (False, "請確認 min_val068 == 7！")

    def _chk_688_fill(g):
        c = _latest_cell(cells, lambda c: {"line_str", "tot068"} <= c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None or not (_has_call_name(c["tree"], "map") and _has_call_name(c["tree"], "split")):
            return (False, "請在 6-8-8 填空題填入 map(int, line_str.split())！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"line_str": "10 20 30"})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"line_str": "5 15"})
        if ok1 and ns1.get("tot068") == 60 and ok2 and ns2.get("tot068") == 20:
            return (True, "map 與 split 單行解包雙測資通過！")
        return (False, "請確認 '10 20 30' 得 60、'5 15' 得 20！")

    # --- 練習題 ---
    def _chk_681_prac(g):
        c = _find_by_tag_or_fallback("固定筆數加總", lambda c: {"N068", "tot_sum", "count"} <= c["top_names"])
        if c is None or not (_has_node(c["tree"], ast.For) and _has_accum_in_loop(c["tree"], "tot_sum") and _has_accum_in_loop(c["tree"], "count")):
            return (False, "請撰寫 for 迴圈讀取 N068 筆數值，在迴圈內累加 tot_sum 與 count！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("tot_sum") == 100 and ns.get("count") == 4:
            return (True, "固定 N 筆輸入與累加統計 (100, 4) 正確！")
        return (False, "請確認 tot_sum == 100 且 count == 4！")

    def _chk_682_prac(g):
        c = _find_by_tag_or_fallback("連續 N29 筆成績", lambda c: {"N29", "pss_cnt", "max_sc"} <= c["top_names"])
        if c is None or not (_has_node(c["tree"], ast.For) and _has_accum_in_loop(c["tree"], "pss_cnt") and _has_update_in_loop(c["tree"], "max_sc")):
            return (False, "請撰寫 for 迴圈走訪 N29 輪，統計 pss_cnt 並更新 max_sc！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("pss_cnt") == 2 and ns.get("max_sc") == 80:
            return (True, "N 筆成績及格計數與極值更新 (2, 80) 正確！")
        return (False, "請確認 pss_cnt == 2 且 max_sc == 80！")

    def _chk_683_prac(g):
        c = _find_by_tag_or_fallback("哨兵終止與有效平均值", lambda c: {"tot_wt068", "avg_weight"} <= c["top_names"])
        if c is None or not (
            _has_node(c["tree"], ast.While)
            and _has_node(c["tree"], ast.Break)
            and _has_accum_in_loop(c["tree"], "tot_wt068")
            and _has_accum_in_loop(c["tree"], "count")
            and _has_node(c["tree"], ast.FloorDiv)
        ):
            return (False, "請使用 while 迴圈在遇到 0 時 break，累加 tot_wt068/count 並以 // 計算 avg_weight！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("count") == 3 and ns.get("avg_weight") == 70:
            return (True, "哨兵終止體重統計與平均值計算 (3, 70) 正確！")
        return (False, "請確認 count == 3 且 avg_weight == 70！")

    def _chk_684_prac(g):
        c = _find_by_tag_or_fallback("串流資料末端偵測", lambda c: "tot_chrs" in c["top_names"] and _has_while_true(c["tree"]))
        has_none = any(isinstance(n, ast.Constant) and n.value is None for n in ast.walk(c["tree"])) if c else False
        if c is None or not (_has_while_true(c["tree"]) and _has_node(c["tree"], ast.Break) and has_none and _has_accum_in_loop(c["tree"], "tot_chrs")):
            return (False, "請使用 while True 讀取字串，偵測到 None 時 break 並累加 tot_chrs！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("tot_chrs") == 14:
            return (True, "None 結尾偵測與字串長度累加 (14) 正確！")
        return (False, "請確認 tot_chrs == 14！")

    def _chk_685_prac(g):
        c = _find_by_tag_or_fallback("自然迭代計算偶數平方和", lambda c: "evn_sq_sum" in c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None or not (
            _has_node(c["tree"], ast.For)
            and _has_mod_in_loop(c["tree"], 2)
            and _has_accum_in_loop(c["tree"], "evn_sq_sum")
            and _has_accum_in_loop(c["tree"], "count")
        ):
            return (False, "請走訪數列，篩選偶數（% 2）累加平方和 evn_sq_sum 與個數 count！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("evn_sq_sum") == 52 and ns.get("count") == 2:
            return (True, "串流迭代偶數篩選與平方和統計 (52, 2) 正確！")
        return (False, "請確認 evn_sq_sum == 52 且 count == 2！")

    def _chk_686_prac(g):
        c = _find_by_tag_or_fallback("處理串流平方計算", lambda c: "sum_sq" in c["top_names"] and _has_while_true(c["tree"]))
        if c is None or not (
            _has_while_true(c["tree"])
            and _has_try_eoferror(c["tree"])
            and _has_node(c["tree"], ast.Break)
            and _has_accum_in_loop(c["tree"], "sum_sq")
        ):
            return (False, "請使用 while True + try-except EOFError 計算平方和 sum_sq！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("sum_sq") == 93:
            return (True, "例外攔截串流平方和計算 (93) 正確！")
        return (False, "請確認 sum_sq == 93！")

    def _chk_687_prac(g):
        c = _find_by_tag_or_fallback("串流即時全距", lambda c: {"sum_t", "count_t", "temp_range"} <= c["top_names"])
        if c is None or not (
            _has_node(c["tree"], (ast.For, ast.While))
            and _has_accum_in_loop(c["tree"], "sum_t")
            and _has_accum_in_loop(c["tree"], "count_t")
            and _has_update_in_loop(c["tree"], "max_t068")
            and _has_update_in_loop(c["tree"], "min_t068")
        ):
            return (False, "請以迴圈即時維護 sum_t, count_t, max_t068, min_t068 並算出 temp_range！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("count_t") == 5 and ns.get("sum_t") == 110 and ns.get("max_t068") == 30 and ns.get("min_t068") == 15 and ns.get("temp_range") == 15:
            return (True, "空間 O(1) 氣溫串流統計與全距正確！")
        return (False, "請確認 count_t=5, sum_t=110, max_t068=30, min_t068=15, temp_range=15！")

    def _chk_688_prac(g):
        c = _find_by_tag_or_fallback("向量內積計算", lambda c: {"line1", "line2", "dot"} <= c["top_names"])
        if c is None or not _has_call_name(c["tree"], "split"):
            return (False, "請使用 split() 解包兩行向量並計算內積 dot！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"line1": "3 4", "line2": "2 5"})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"line1": "1 0", "line2": "0 1"})
        if ok1 and ns1.get("dot") == 26 and ok2 and ns2.get("dot") == 0:
            return (True, "兩行向量解析與內積計算雙測資通過！")
        return (False, "請確認 ('3 4','2 5') 得 26、('1 0','0 1') 得 0！")

    # --- 挑戰題 ---
    def _chk_681_chal(g):
        c = _find_by_tag_or_fallback("哨兵值終止邏輯", lambda c: {"tot_wthd", "cstm_cnt"} <= c["top_names"])
        if c is None or not (
            _has_while_true(c["tree"])
            and _has_node(c["tree"], ast.Break)
            and _has_accum_in_loop(c["tree"], "tot_wthd")
            and _has_accum_in_loop(c["tree"], "cstm_cnt")
        ):
            return (False, "請使用 while True 搭配哨兵值 0 與 break 統計 tot_wthd 與 cstm_cnt！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("cstm_cnt") == 3 and ns.get("tot_wthd") == 400:
            return (True, "提款哨兵終止邏輯與金額結算 (3, 400) 完全正確！")
        return (False, "請確認 cstm_cnt == 3 且 tot_wthd == 400！")

    def _chk_682_chal(g):
        c = _find_by_tag_or_fallback("雙層固定筆數輸入架構", lambda c: {"T068", "grndtot068"} <= c["top_names"])
        if c is None or not (_loop_depth(c["tree"]) >= 2 and _has_accum_in_loop(c["tree"], "grndtot068")):
            return (False, "請撰寫雙層迴圈（外層 T068、內層 N），計算全組別總和 grndtot068！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("grndtot068") == 66:
            return (True, "多組測資雙層迴圈累加總和 (66) 正確！")
        return (False, "請確認 grndtot068 == 66！")

    def _chk_683_chal(g):
        c = _find_by_tag_or_fallback("曼哈頓距離加總", lambda c: "tot_manh" in c["top_names"] and _has_node(c["tree"], ast.While))
        if c is None or not (
            _has_node(c["tree"], ast.While)
            and _has_node(c["tree"], ast.Break)
            and _has_call_name(c["tree"], "abs")
            and _has_accum_in_loop(c["tree"], "tot_manh")
        ):
            return (False, "請以 while 與 break 檢查 (0, 0) 結束標記，使用 abs() 累加曼哈頓距離 tot_manh！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("tot_manh") == 21:
            return (True, "雙哨兵 (0, 0) 複合條件中斷與曼哈頓距離總和 (21) 正確！")
        return (False, "請確認 tot_manh == 21！")

    def _chk_684_chal(g):
        c = _find_by_tag_or_fallback("逐行整數讀取直至 EOF", lambda c: {"tot_lns", "grand_sum"} <= c["top_names"])
        has_none = any(isinstance(n, ast.Constant) and n.value is None for n in ast.walk(c["tree"])) if c else False
        if c is None or not (
            _has_node(c["tree"], (ast.While, ast.For))
            and has_none
            and _has_accum_in_loop(c["tree"], "tot_lns")
            and _has_accum_in_loop(c["tree"], "grand_sum")
        ):
            return (False, "請在讀取到 None 前累加整數至 grand_sum，並計算 tot_lns！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("tot_lns") == 4 and ns.get("grand_sum") == 120:
            return (True, "EOF 逐行整數統計行數與總和 (4, 120) 完全正確！")
        return (False, "請確認 tot_lns == 4 且 grand_sum == 120！")

    def _chk_685_chal(g):
        c = _find_by_tag_or_fallback("單行多值自然迭代", lambda c: "max_area" in c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None or not (
            _has_node(c["tree"], ast.For)
            and _has_call_name(c["tree"], "split")
            and _has_update_in_loop(c["tree"], "max_area")
        ):
            return (False, "請走訪每行字串，使用 split() 解包並更新最大面積 max_area！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("max_area") == 16:
            return (True, "單行多值解包與極值面積比對 (16) 完全正確！")
        return (False, "請確認 max_area == 16！")

    def _chk_686_chal(g):
        c = _find_by_tag_or_fallback("比大小極值更新", lambda c: {"max_t", "min_t", "range_t"} <= c["top_names"])
        if c is None or not (
            _has_while_true(c["tree"])
            and _has_try_eoferror(c["tree"])
            and _has_node(c["tree"], ast.Break)
            and _has_update_in_loop(c["tree"], "max_t")
            and _has_update_in_loop(c["tree"], "min_t")
        ):
            return (False, "請使用 while True + try-except EOFError 維護 max_t, min_t 並算出 range_t！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("max_t") == 31 and ns.get("min_t") == 18 and ns.get("range_t") == 13:
            return (True, "串流氣溫極值即時更新與全距 (31, 18, 13) 正確！")
        return (False, "請確認 max_t == 31, min_t == 18, range_t == 13！")

    def _chk_687_chal(g):
        c = _find_by_tag_or_fallback("串流及格率", lambda c: {"tot_plr", "pss_plr", "pass_rate"} <= c["top_names"])
        if c is None or not (
            _has_node(c["tree"], (ast.For, ast.While))
            and _has_accum_in_loop(c["tree"], "tot_plr")
            and _has_accum_in_loop(c["tree"], "pss_plr")
            and _has_node(c["tree"], ast.FloorDiv)
        ):
            return (False, "請以迴圈統計 tot_plr 與 pss_plr，並以 // 計算 pass_rate！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("tot_plr") == 6 and ns.get("pss_plr") == 4 and ns.get("pass_rate") == 66:
            return (True, "串流及格率整數百分比運算 (6, 4, 66%) 正確！")
        return (False, "請確認 tot_plr == 6, pss_plr == 4, pass_rate == 66！")

    def _chk_688_chal(g):
        c = _find_by_tag_or_fallback("終極通關", lambda c: "tot_qlfd" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None or not (
            _loop_depth(c["tree"]) >= 2
            and _has_call_name(c["tree"], "split")
            and _has_accum_in_loop(c["tree"], "tot_qlfd")
        ):
            return (False, "請撰寫雙層迴圈搭配 split()，統計合格總數 tot_qlfd 並輸出各組總和！")
        ok, out, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("tot_qlfd") == 4 and "140" in out and "165" in out:
            return (True, "雙組測資合格門檻加總 (140, 165) 與計數 (4) 完全正確！")
        return (False, "請確認 tot_qlfd == 4 且輸出含第 1 組 140 與第 2 組 165！")

    test_cases = [
        ("6-8-1", "範例題", "執行三大輸入模式骨架範例", 4, (), _chk_681_demo),
        ("6-8-1", "填空題", "讀取首行 T 並走訪 T 次 (T, tot_prcs)", 4, ("tot_prcs",), _chk_681_fill),
        ("6-8-1", "練習題", "固定 N 筆加總與筆數統計 (tot_sum, count)", 4, ("tot_sum", "count"), _chk_681_prac),
        ("6-8-1", "挑戰題", "櫃檯提款哨兵值 0 終止 (cstm_cnt, tot_wthd)", 4, ("cstm_cnt", "tot_wthd"), _chk_681_chal),

        ("6-8-2", "範例題", "執行首行給定 N 讀取範例", 3, ("demo_sim_n", "demo_ts068"), _chk_682_demo),
        ("6-8-2", "填空題", "底線 _ 慣例走訪 N28 次", 3, (), _chk_682_fill),
        ("6-8-2", "練習題", "N29 筆成績統計及格人數與最高分", 3, ("pss_cnt", "max_sc"), _chk_682_prac),
        ("6-8-2", "挑戰題", "雙層巢狀多測資框架加總 (grndtot068)", 3, ("grndtot068",), _chk_682_chal),

        ("6-8-3", "範例題", "執行哨兵值 0 結束模板範例", 3, ("demo_vcnt", "demo_tsum2"), _chk_683_demo),
        ("6-8-3", "填空題", "while True 與哨兵 -1 煞車", 3, (), _chk_683_fill),
        ("6-8-3", "練習題", "哨兵 0 終止體重累加與平均 (avg_weight)", 3, ("avg_weight", "tot_wt068"), _chk_683_prac),
        ("6-8-3", "挑戰題", "雙哨兵 (0, 0) 曼哈頓距離加總 (tot_manh)", 3, ("tot_manh",), _chk_683_chal),

        ("6-8-4", "範例題", "執行 EOF 本質說明範例", 3, (), _chk_684_demo),
        ("6-8-4", "填空題", "Windows 與 Linux/Mac EOF 快捷鍵認知", 3, ("wineofkey", "unxeofkey"), _chk_684_fill),
        ("6-8-4", "練習題", "模擬 None 串流末端字串長度加總 (tot_chrs)", 3, ("tot_chrs",), _chk_684_prac),
        ("6-8-4", "挑戰題", "逐行整數讀取至 EOF 總和與行數", 3, ("grand_sum", "tot_lns"), _chk_684_chal),

        ("6-8-5", "範例題", "執行 sys.stdin 自然走訪範例", 3, (), _chk_685_demo),
        ("6-8-5", "填空題", "sys.stdin 自然走訪語法", 3, (), _chk_685_fill),
        ("6-8-5", "練習題", "自然迭代偶數平方和 (evn_sq_sum)", 3, ("evn_sq_sum",), _chk_685_prac),
        ("6-8-5", "挑戰題", "單行多值解包求矩形最大面積 (max_area)", 3, ("max_area",), _chk_685_chal),

        ("6-8-6", "範例題", "執行 try-except EOFError 模板範例", 3, (), _chk_686_demo),
        ("6-8-6", "填空題", "try-except 攔截 EOFError 骨架", 3, (), _chk_686_fill),
        ("6-8-6", "練習題", "try-except 平方和連續累加 (sum_sq)", 3, ("sum_sq",), _chk_686_prac),
        ("6-8-6", "挑戰題", "EOF 氣溫極值更新與全距 (max_t, min_t, range_t)", 3, ("max_t", "min_t", "range_t"), _chk_686_chal),

        ("6-8-7", "範例題", "執行 O(1) 串流即時運算範例", 3, ("demo_t068", "demo_c068", "demo_mval", "demo_a068"), _chk_687_demo),
        ("6-8-7", "填空題", "串流即時維護最小值 (min_val068 = 7)", 3, ("min_val068",), _chk_687_fill),
        ("6-8-7", "練習題", "氣溫串流統計與全距 (temp_range)", 3, ("count_t", "sum_t", "temp_range"), _chk_687_prac),
        ("6-8-7", "挑戰題", "串流及格率統計 (pass_rate = 66)", 3, ("tot_plr", "pss_plr", "pass_rate"), _chk_687_chal),

        ("6-8-8", "範例題", "執行 APCS 複合輸入骨架範例", 3, ("demo_t", "demo_strong_count"), _chk_688_demo),
        ("6-8-8", "填空題", "單行多值整數映射語法 (map/split)", 3, ("tot068",), _chk_688_fill),
        ("6-8-8", "練習題", "連續兩行向量內積計算 (dot)", 3, ("dot",), _chk_688_prac),
        ("6-8-8", "挑戰題", "APCS 多組門檻過濾累加 (tot_qlfd)", 3, ("tot_qlfd",), _chk_688_chal),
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
        badge = '🏆【全章大滿貫榮譽徽章】串流與輸入處理大師！APCS 實作題破關神手！'
    elif total_score >= 80:
        badge = '🥇【優秀晉級徽章】對 EOF 與串流輸入已有相當敏銳的掌握度！'
    elif total_score >= 60:
        badge = '🥈【及格認證徽章】掌握基本輸入模式，多加練習即可更加熟練！'
    else:
        badge = '💡【尚在探索徽章】別氣餒！仔細觀察迴圈終止條件與 map 解包語法，再次挑戰吧！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 6-8：EOF 與串流輸入模式 —— 自動評分報告")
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
        for line in lines:
            print(line)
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
    # 鐵律：絕不產生任何本地日誌暫存檔。
    # --------------------------------------------------------------------------
    log_data = {
        "unit": "6-8",
        "unit_title": "EOF 與串流輸入模式",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_6_8.py",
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
auto_grade_unit_6_8()

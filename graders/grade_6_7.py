# ==============================================================================
# 🧪 《PythAPCS123》單元 6-7：迴圈控制變數的常見天坑與除錯防禦 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_6_7.py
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


def auto_grade_unit_6_7(env=None):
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
        "棋盤走子",
        "動態能量損耗走訪",
        "密閉整數區間偶數和",
        "負步進位階轉換",
        "空迴圈防禦",
        "質數判定安全提取",
        "對數折半縮小",
        "考拉茲猜想",
        "座標和矩陣正確計數",
        "三重獨立變數",
        "每列偶數計數器獨立統計",
        "多回合質數檢驗旗標",
        "數字序列峰值計數",
        "連續減法模擬",
        "偶數最大值查找",
        "二維方陣特定數字出現頻率",
    )

    # --- 範例題 (8 題：4 + 7*3 = 25) ---
    def _chk_671_demo(g):
        return _demo_check(
            lambda e: _latest_cell(cells, lambda c: "demo_i" in c["top_names"] and _has_str_lit(c["tree"], "手動竄改計數變數"), include_demo=True) is not None,
            "範例 6-7-1 已執行！",
            "請先執行 6-7-1 的範例儲存格。",
        )
    def _chk_672_demo(g):
        return _demo_check(lambda e: e.get("demo_w_sum") == 10 and e.get("demo_c_sum") == 15, "範例 6-7-2 已執行！", "請先執行 6-7-2 的範例儲存格。")
    def _chk_673_demo(g):
        return _demo_check(lambda e: e.get("demo_num") == 13, "範例 6-7-3 已執行！", "請先執行 6-7-3 的範例儲存格。")
    def _chk_674_demo(g):
        return _demo_check(lambda e: e.get("demo_c067") == 3 and e.get("demo_n067") == 5, "範例 6-7-4 已執行！", "請先執行 6-7-4 的範例儲存格。")
    def _chk_675_demo(g):
        return _demo_check(lambda e: e.get("demo_bad") == 9 and e.get("demo_good") == 9, "範例 6-7-5 已執行！", "請先執行 6-7-5 的範例儲存格。")
    def _chk_676_demo(g):
        return _demo_check(lambda e: e.get("demo_pllt") == 60 and e.get("demo_clean") == 20, "範例 6-7-6 已執行！", "請先執行 6-7-6 的範例儲存格。")
    def _chk_677_demo(g):
        return _demo_check(lambda e: e.get("demo_vwrng") == 5 and e.get("demo_v_crr") == 6, "範例 6-7-7 已執行！", "請先執行 6-7-7 的範例儲存格。")
    def _chk_678_demo(g):
        return _demo_check(lambda e: e.get("demo_n13") == 10 and e.get("demo_s067") == 18, "範例 6-7-8 已執行！", "請先執行 6-7-8 的範例儲存格。")

    # --- 填空題 ---
    def _chk_671_fill(g):
        c = _latest_cell(cells, lambda c: "last_seen" in c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None or not _has_node(c["tree"], ast.Break):
            return (False, "請在 6-7-1 填空題空格填入正確煞車關鍵字 break！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("last_seen") == 4:
            return (True, "中斷關鍵字 break 填寫正確，停機最後記錄為 4！")
        return (False, "請確認 last_seen == 4！")

    def _chk_672_fill(g):
        c = _latest_cell(cells, lambda c: "count_runs" in c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None or not _has_neg_step_range(c["tree"]):
            return (False, "請在 6-7-2 填空題填入負步進 range(10, 0, -1)！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("count_runs") == 10:
            return (True, "負步進折返跑邊界 range(10, 0, -1) 填寫正確！")
        return (False, "請確認 count_runs == 10！")

    def _chk_673_fill(g):
        c = _latest_cell(cells, lambda c: "tg_fnd" in c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None or not _has_node(c["tree"], ast.Break):
            return (False, "請在 6-7-3 填空題填入 tg_fnd = candidate 並立刻 break！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("tg_fnd") == 37:
            return (True, "獨立變數承接與 break 終止填寫正確！")
        return (False, "請確認 tg_fnd == 37！")

    def _chk_674_fill(g):
        c = _latest_cell(cells, lambda c: {"bttr", "cycles"} <= c["top_names"] and _has_node(c["tree"], ast.While))
        if c is None:
            return (False, "請在 6-7-4 填空題填入電量扣除指令 bttr -= 2！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("bttr") == 0 and ns.get("cycles") == 5:
            return (True, "while 步進更新指令 bttr -= 2 填寫正確！")
        return (False, "請確認 bttr == 0 且 cycles == 5！")

    def _chk_675_fill(g):
        c = _latest_cell(cells, lambda c: "totstar067" in c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None or not _has_distinct_nested_for(c["tree"], 2):
            return (False, "請在 6-7-5 填空題將內層變數修正為與 row 不同的 col！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("totstar067") == 12:
            return (True, "內層計數器獨立命名 col 填寫正確，12 顆星無誤！")
        return (False, "請確認 totstar067 == 12！")

    def _chk_676_fill(g):
        c = _latest_cell(cells, lambda c: _loop_depth(c["tree"]) >= 2 and _has_reset_in_outer_loop(c["tree"], "student_total", 0))
        if c is None:
            return (False, "請在 6-7-6 填空題外層迴圈內將 student_total 歸零（student_total = 0）！")
        ok, out, _ = _run_with_overrides(c["tree"], {})
        if ok and out.count("160") >= 3:
            return (True, "每回合累加器事前歸零 student_total = 0 填寫正確！")
        return (False, "請確認三位學生皆印出個人總分 160 分！")

    def _chk_677_fill(g):
        c = _latest_cell(cells, lambda c: {"num_val", "div_count"} <= c["top_names"] and _has_node(c["tree"], ast.While))
        if c is None:
            return (False, "請在 6-7-7 填空題補齊 num_val % 2 與 num_val // 2！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"num_val": 24})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"num_val": 40})
        if ok1 and ns1.get("div_count") == 3 and ns1.get("num_val") == 3 and ok2 and ns2.get("div_count") == 3 and ns2.get("num_val") == 5:
            return (True, "因數連續整除條件與縮半雙測資通過！")
        return (False, "請確認 num_val=24 得 (3, 3)、num_val=40 得 (3, 5)！")

    def _chk_678_fill(g):
        c = _latest_cell(cells, lambda c: _loop_depth(c["tree"]) >= 2 and _has_reset_in_outer_loop(c["tree"], "odd_count", 0))
        if c is None:
            return (False, "請在 6-7-8 填空題填入 odd_count = 0 與邊界 6！")
        ok, out, _ = _run_with_overrides(c["tree"], {})
        if ok and out.count("3 個") >= 2:
            return (True, "考場四問歸零與正確邊界 range(1, 6) 填寫正確！")
        return (False, "請確認兩組測資皆印出 3 個奇數！")

    # --- 練習題 ---
    def _chk_671_prac(g):
        c = _find_by_tag_or_fallback("棋盤走子", lambda c: "tot_stps" in c["top_names"] and _has_node(c["tree"], ast.While))
        if c is None or not (_has_node(c["tree"], ast.While) and _has_accum_in_loop(c["tree"], "tot_stps")):
            return (False, "請撰寫 while 迴圈實現踩到彈簧跳步，統計 tot_stps！")
        has_jump = any(
            isinstance(n, ast.AugAssign) and isinstance(n.op, ast.Add) and isinstance(n.value, ast.Constant) and n.value.value == 3
            or (isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add) and any(isinstance(x, ast.Constant) and x.value == 3 for x in (n.left, n.right)))
            for n in ast.walk(c["tree"])
        )
        if not has_jump:
            return (False, "請在踩到座標 3 時將座標一次向前跳躍 3 格（+ 3）！")
        ok, out, ns = _run_with_overrides(c["tree"], {})
        coord_lines = [ln for ln in out.splitlines() if "停留" in ln or "座標" in ln]
        if ok and ns.get("tot_stps") == 8 and all(str(k) in out for k in (0, 3, 6, 9)) and not any("：4" in ln or "：5" in ln for ln in coord_lines):
            return (True, "while 自由步進彈簧跳躍模擬 (tot_stps=8) 正確！")
        return (False, "請確認 tot_stps == 8 且路徑為 0->1->2->3->6->7->8->9！")

    def _chk_672_prac(g):
        c = _find_by_tag_or_fallback("密閉整數區間偶數和", lambda c: {"low067", "hgh", "evn_sum"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請走訪 range(low067, hgh + 1) 計算閉區間偶數和！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"low067": 4, "hgh": 10})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"low067": 3, "hgh": 7})
        if ok1 and ns1.get("evn_sum") == 28 and ok2 and ns2.get("evn_sum") == 10:
            return (True, "閉區間端點偶數和雙測資通過！")
        return (False, "請確認 (4, 10) 得 28、(3, 7) 得 10！")

    def _chk_673_prac(g):
        c = _find_by_tag_or_fallback("空迴圈防禦", lambda c: {"start", "end", "answer"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請預設 answer = -1，若在 range(start, end) 找到 > 50 則更新並 break！")
        for s_val, e_val, exp in ((40, 60, 51), (70, 60, -1), (10, 50, -1)):
            ok, _, ns = _run_with_overrides(c["tree"], {"start": s_val, "end": e_val})
            if not ok or ns.get("answer") != exp:
                return (False, f"當 start={s_val}, end={e_val} 時 answer 應為 {exp}！")
        return (True, "空迴圈防禦與預設值守護三測資通過！")

    def _chk_674_prac(g):
        c = _find_by_tag_or_fallback("對數折半縮小", lambda c: {"N067", "halves"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.While):
            return (False, "請在 while N067 > 1 中 N067 //= 2 並累加 halves 次數！")
        for n_val, exp in ((16, 4), (25, 4), (1, 0)):
            ok, _, ns = _run_with_overrides(c["tree"], {"N067": n_val})
            if not ok or ns.get("halves") != exp:
                return (False, f"當 N067={n_val} 時 halves 應為 {exp}！")
        return (True, "對數折半縮小安全計數三測資通過！")

    def _chk_675_prac(g):
        c = _find_by_tag_or_fallback("座標和矩陣正確計數", lambda c: {"R067", "C067", "even_cells"} <= c["top_names"])
        if c is None or not _has_distinct_nested_for(c["tree"], 2):
            return (False, "請使用雙層獨立迴圈變數 r 與 c，統計 (r + c) % 2 == 0 的格子數！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"R067": 3, "C067": 3})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"R067": 2, "C067": 3})
        if ok1 and ns1.get("even_cells") == 5 and ok2 and ns2.get("even_cells") == 3:
            return (True, "獨立變數二維座標偶數和計數雙測資通過！")
        return (False, "請確認 (3, 3) 得 5、(2, 3) 得 3！")

    def _chk_676_prac(g):
        c = _find_by_tag_or_fallback("每列偶數計數器獨立統計", lambda c: "lstrowevn" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None or not (_has_reset_in_outer_loop(c["tree"], "row_even_count", 0) and _has_mod_in_loop(c["tree"], 2)):
            return (False, "請在每列外層迴圈開頭將 row_even_count 歸零，並統計每列偶數個數！")
        ok, out, ns = _run_with_overrides(c["tree"], {})
        lines = [ln for ln in out.splitlines() if "偶數" in ln or "第" in ln]
        joined = "\n".join(lines)
        if ok and ns.get("lstrowevn") == 1 and "1" in joined and "3" in joined:
            return (True, "雙重迴圈每列獨立歸零與末列偶數統計正確！")
        return (False, "請確認 lstrowevn == 1 且依序印出第 1/2/3 列偶數數量 (1, 3, 1)！")

    def _chk_677_prac(g):
        c = _find_by_tag_or_fallback("數字序列峰值計數", lambda c: "peak_count" in c["top_names"])
        if c is None or not (_has_node(c["tree"], (ast.For, ast.While)) and _has_mod_in_loop(c["tree"], 11) and _has_accum_in_loop(c["tree"], "peak_count")):
            return (False, "請走訪 i=0~9 計算 height = (i * 7) % 11，統計 > 5 的 peak_count！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("peak_count") == 5:
            return (True, "序列高度點精準受檢高峰點統計 (5 點) 正確！")
        return (False, "請確認 peak_count == 5！")

    def _chk_678_prac(g):
        c = _find_by_tag_or_fallback("偶數最大值查找", lambda c: {"A", "B", "max_even"} <= c["top_names"])
        if c is None or not (_has_node(c["tree"], ast.For) and _has_node(c["tree"], ast.Break)):
            return (False, "請倒序搜尋 [A, B] 區間最大偶數，找到即 break！")
        for a_val, b_val, exp in ((11, 19, 18), (11, 11, -1), (4, 9, 8)):
            ok, _, ns = _run_with_overrides(c["tree"], {"A": a_val, "B": b_val})
            if not ok or ns.get("max_even") != exp:
                return (False, f"當 A={a_val}, B={b_val} 時 max_even 應為 {exp}！")
        return (True, "包含端點 B 倒序搜尋最大偶數三測資通過！")

    # --- 挑戰題 ---
    def _chk_671_chal(g):
        c = _find_by_tag_or_fallback("動態能量損耗走訪", lambda c: {"final_x", "enrg067", "stps067"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.While):
            return (False, "請使用 while enrg067 > 0 模擬奇偶能量消耗！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"enrg067": 12})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"enrg067": 7})
        if ok1 and ns1.get("final_x") == 12 and ns1.get("stps067") == 6 and ok2 and ns2.get("final_x") == 7 and ns2.get("stps067") == 4:
            return (True, "能量消耗與步進前進雙測資通過！")
        return (False, "請確認 enrg067=12 得 (12, 6)、enrg067=7 得 (7, 4)！")

    def _chk_672_chal(g):
        c = _find_by_tag_or_fallback("負步進位階轉換", lambda c: "nonngtvcnt" in c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None or not (_has_neg_step_range(c["tree"]) and _has_accum_in_loop(c["tree"], "nonngtvcnt")):
            return (False, "請使用負步進 range 走訪 5 到 -5（步進 -2），在迴圈內累加 nonngtvcnt！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("nonngtvcnt") == 3:
            return (True, "包含端點 -5 降溫走訪與非負次數 (3 次) 驗證成功！")
        return (False, "請確認 nonngtvcnt == 3！")

    def _chk_673_chal(g):
        c = _find_by_tag_or_fallback("質數判定安全提取", lambda c: {"tg_num067", "is_prime", "fctr_fnd"} <= c["top_names"])
        if c is None or not (_has_node(c["tree"], ast.For) and _has_node(c["tree"], ast.Break)):
            return (False, "請以 for 迴圈搭配 break 檢查 tg_num067 是否為質數，記錄 is_prime 與 fctr_fnd！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"tg_num067": 29})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"tg_num067": 35})
        if ok1 and ns1.get("is_prime") is True and ns1.get("fctr_fnd") == 0 and ok2 and ns2.get("is_prime") is False and ns2.get("fctr_fnd") == 5:
            return (True, "質數檢驗因數安全提取雙測資通過！")
        return (False, "請確認 29 得 (True, 0)、35 得 (False, 5)！")

    def _chk_674_chal(g):
        c = _find_by_tag_or_fallback("考拉茲猜想", lambda c: {"collatz_n", "step_count"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.While):
            return (False, "請以 while 迴圈模擬考拉茲猜想，統計 step_count！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"collatz_n": 12})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"collatz_n": 6})
        if ok1 and ns1.get("step_count") == 9 and ok2 and ns2.get("step_count") == 8:
            return (True, "考拉茲 3n+1 步數統計雙測資通過！")
        return (False, "請確認 collatz_n=12 得 9、collatz_n=6 得 8！")

    def _chk_675_chal(g):
        c = _find_by_tag_or_fallback("三重獨立變數", lambda c: {"dim_x", "dim_y", "dim_z", "mtch_pt"} <= c["top_names"])
        if c is None or not _has_distinct_nested_for(c["tree"], 3):
            return (False, "請使用三重互不衝突的迴圈變數 x_pos, y_pos, z_pos 完成體積走訪！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"dim_x": 2, "dim_y": 3, "dim_z": 4})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"dim_x": 3, "dim_y": 3, "dim_z": 3})
        if ok1 and ns1.get("mtch_pt") == 8 and ok2 and ns2.get("mtch_pt") == 9:
            return (True, "三重獨立變數立體座標點雙測資通過！")
        return (False, "請確認 (2, 3, 4) 得 8、(3, 3, 3) 得 9！")

    def _chk_676_chal(g):
        c = _find_by_tag_or_fallback("多回合質數檢驗旗標", lambda c: "prm_tot" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None or not (
            _loop_depth(c["tree"]) >= 2
            and _has_node(c["tree"], ast.Break)
            and _has_reset_in_outer_loop(c["tree"], "is_prime", True)
            and _has_mod_in_loop(c["tree"])
            and _has_accum_in_loop(c["tree"], "prm_tot")
        ):
            return (False, "請每回合將 is_prime 重設為 True，以取餘與 break 檢查並累加 prm_tot！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("prm_tot") == 1:
            return (True, "多回合獨立重設 is_prime 旗標 (質數個數 1) 成功！")
        return (False, "請確認 prm_tot == 1！")

    def _chk_677_chal(g):
        c = _find_by_tag_or_fallback("連續減法模擬", lambda c: {"dividend", "dvsr", "sub_times"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.While):
            return (False, "請使用 while 迴圈連續減去 dvsr 模擬除法與餘數！")
        if _has_node(c["tree"], (ast.Mod, ast.FloorDiv)):
            return (False, "本題要求不使用 % 與 //，請以連續減法 while 迴圈實作！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"dividend": 38, "dvsr": 7})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"dividend": 20, "dvsr": 6})
        r1 = ns1.get("rmnd", ns1.get("dividend"))
        r2 = ns2.get("rmnd", ns2.get("dividend"))
        if ok1 and ns1.get("sub_times") == 5 and r1 == 3 and ok2 and ns2.get("sub_times") == 3 and r2 == 2:
            return (True, "連續減法模擬商數與餘數雙測資通過！")
        return (False, "請確認 (38, 7) 得商 5 餘 3、(20, 6) 得商 3 餘 2！")

    def _chk_678_chal(g):
        c = _find_by_tag_or_fallback("二維方陣特定數字出現頻率", lambda c: {"N26", "zero_freq"} <= c["top_names"])
        if c is None or not _has_distinct_nested_for(c["tree"], 2):
            return (False, "請使用雙層獨立迴圈變數 r, c 統計 (r * c) % 5 == 0 次數！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"N26": 4})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"N26": 5})
        if ok1 and ns1.get("zero_freq") == 0 and ok2 and ns2.get("zero_freq") == 9:
            return (True, "二維方陣 0 出現頻率雙測資 (0, 9) 驗證成功！")
        return (False, "請確認 N26=4 得 0、N26=5 得 9！")

    test_cases = [
        ("6-7-1", "範例題", "執行 for 迴圈竄改失效範例", 4, ("demo_i",), _chk_671_demo),
        ("6-7-1", "填空題", "替換手動竄改為正確煞車 (break)", 4, ("last_seen",), _chk_671_fill),
        ("6-7-1", "練習題", "棋盤彈簧跳步模擬 (tot_stps = 8)", 4, ("tot_stps",), _chk_671_prac),
        ("6-7-1", "挑戰題", "機器人動態能量損耗走訪 (final_x, stps067)", 4, ("final_x", "stps067"), _chk_671_chal),

        ("6-7-2", "範例題", "執行差一錯誤對照範例", 3, ("demo_w_sum", "demo_c_sum"), _chk_672_demo),
        ("6-7-2", "填空題", "折返跑倒數點名 (range(10, 0, -1))", 3, ("count_runs",), _chk_672_fill),
        ("6-7-2", "練習題", "閉區間端點偶數和 (evn_sum)", 3, ("evn_sum",), _chk_672_prac),
        ("6-7-2", "挑戰題", "包含端點負步進降溫 (nonngtvcnt = 3)", 3, ("nonngtvcnt",), _chk_672_chal),

        ("6-7-3", "範例題", "執行迴圈變數殘留值範例", 3, ("demo_num",), _chk_673_demo),
        ("6-7-3", "填空題", "外顯獨立變數承接搜尋結果 (tg_fnd)", 3, ("tg_fnd",), _chk_673_fill),
        ("6-7-3", "練習題", "空迴圈防禦與預設值守護 (answer)", 3, ("answer",), _chk_673_prac),
        ("6-7-3", "挑戰題", "質數因數安全提取 (is_prime, fctr_fnd)", 3, ("is_prime", "fctr_fnd"), _chk_673_chal),

        ("6-7-4", "範例題", "執行 while 安全推進範例", 3, ("demo_c067", "demo_n067"), _chk_674_demo),
        ("6-7-4", "填空題", "補齊電量扣除步進 (bttr -= 2)", 3, ("bttr", "cycles"), _chk_674_fill),
        ("6-7-4", "練習題", "對數折半縮小安全計數 (halves)", 3, ("halves",), _chk_674_prac),
        ("6-7-4", "挑戰題", "考拉茲猜想抵達 1 步數 (step_count)", 3, ("step_count",), _chk_674_chal),

        ("6-7-5", "範例題", "執行巢狀迴圈同名互踩範例", 3, ("demo_bad", "demo_good"), _chk_675_demo),
        ("6-7-5", "填空題", "內層變數修正為獨立 col (totstar067)", 3, ("totstar067",), _chk_675_fill),
        ("6-7-5", "練習題", "獨立變數二維座標偶數和 (even_cells)", 3, ("even_cells",), _chk_675_prac),
        ("6-7-5", "挑戰題", "三重獨立變數立體座標點 (mtch_pt)", 3, ("mtch_pt",), _chk_675_chal),

        ("6-7-6", "範例題", "執行累加器狀態污染對比範例", 3, ("demo_pllt", "demo_clean"), _chk_676_demo),
        ("6-7-6", "填空題", "每回合外層開始前歸零 (student_total)", 3, (), _chk_676_fill),
        ("6-7-6", "練習題", "每列偶數獨立歸零統計 (lstrowevn)", 3, ("lstrowevn",), _chk_676_prac),
        ("6-7-6", "挑戰題", "多回合質數檢驗旗標歸零 (prm_tot = 1)", 3, ("prm_tot",), _chk_676_chal),

        ("6-7-7", "範例題", "執行雙重推進漏跑對比範例", 3, ("demo_vwrng", "demo_v_crr"), _chk_677_demo),
        ("6-7-7", "填空題", "因數連續除盡條件與縮小 (num_val)", 3, ("div_count",), _chk_677_fill),
        ("6-7-7", "練習題", "高度序列高峰點計數 (peak_count = 5)", 3, ("peak_count",), _chk_677_prac),
        ("6-7-7", "挑戰題", "連續減法模擬取餘數 (sub_times)", 3, ("sub_times",), _chk_677_chal),

        ("6-7-8", "範例題", "執行考場四問 SOP 範例", 3, ("demo_n13", "demo_s067"), _chk_678_demo),
        ("6-7-8", "填空題", "考場四問修正歸零與包含端點 (odd_count)", 3, (), _chk_678_fill),
        ("6-7-8", "練習題", "區間最大偶數倒序搜尋 (max_even)", 3, ("max_even",), _chk_678_prac),
        ("6-7-8", "挑戰題", "二維方陣 0 出現頻率檢核 (zero_freq)", 3, ("zero_freq",), _chk_678_chal),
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
        badge = '🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通迴圈控制變數避坑指南，考場四問與狀態隔離無懈可擊！'
    elif total_score >= 80:
        badge = '🥈 卓越冒險者（銀牌徽章 🥈）—— 表現優異，差一錯誤防禦與變數外溢隔離思維嚴密！'
    elif total_score >= 60:
        badge = '🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目微調狀態歸零或步進更新！'
    else:
        badge = '🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 6-7：迴圈控制變數的常見天坑與除錯防禦 —— 自動評分報告")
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
        "unit": "6-7",
        "unit_title": "迴圈控制變數的常見天坑與除錯防禦",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_6_7.py",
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
auto_grade_unit_6_7()

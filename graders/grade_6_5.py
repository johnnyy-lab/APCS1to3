# ==============================================================================
# 🧪 《PythAPCS123》單元 6-5：雙重與多重巢狀迴圈（時鐘模型與維度展開） —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_6_5.py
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
NOTEBOOK_FILE = "PythAPCS123_6-5_nested_loops_and_clock_model.ipynb"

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


def auto_grade_unit_6_5(env=None):
    import io
    import re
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

    def _count_node(tree, node_types):
        return sum(1 for n in ast.walk(tree) if isinstance(n, node_types))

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

    def _has_orelse(tree, loop_cls):
        return any(
            isinstance(n, loop_cls) and len(n.orelse) > 0
            for n in ast.walk(tree)
        )

    def _pattern_lines(out):
        return [ln.rstrip() for ln in out.splitlines() if ln.strip()]

    def _contains_subseq_lines(lines, expected):
        m = len(expected)
        for i in range(len(lines) - m + 1):
            if lines[i:i + m] == expected:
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

    def _run_with_overrides(tree, overrides):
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
        return _run_sandbox(t)

    def _demo_check(value_check, ok_msg, fail_msg):
        if value_check(env):
            return (True, ok_msg)
        return (False, fail_msg)

    ALL_TAGS = (
        "保全人員巡邏大樓房間",
        "籃球投籃自主訓練",
        "二維座標乘積篩選",
        "棋盤黑白染色統計",
        "二維乘積表排版",
        "斑馬線條紋矩陣排版",
        "餘數矩陣排版",
        "加法方陣與對角線元素和",
        "階梯數列總和計算",
        "倒階梯遞減走訪",
        "目標和兩數匹配",
        "畢氏三元數",
        "二維搜尋目標和與步數統計",
        "半質數拆解",
        "三角形三邊長整數解枚舉",
        "湊零錢硬幣枚舉",
    )

    # --- 範例題 (8 題：4 + 7*3 = 25) ---
    def _chk_651_demo(g):
        return _demo_check(lambda e: e.get("demo_hour") == 2 and e.get("demo_minute") == 45, "範例 6-5-1 已執行！", "請先執行 6-5-1 的範例儲存格。")
    def _chk_652_demo(g):
        return _demo_check(lambda e: e.get("demo_totpt") == 6, "範例 6-5-2 已執行！", "請先執行 6-5-2 的範例儲存格。")
    def _chk_653_demo(g):
        return _demo_check(lambda e: e.get("demo_h") == 3 and e.get("demo_w") == 4, "範例 6-5-3 已執行！", "請先執行 6-5-3 的範例儲存格。")
    def _chk_654_demo(g):
        return _demo_check(
            lambda e: _latest_cell(cells, lambda c: "demo_i" in c["top_names"] and _has_str_lit(c["tree"], "迷你 3x3 乘法表"), include_demo=True) is not None,
            "範例 6-5-4 已執行！",
            "請先執行 6-5-4 的範例儲存格。",
        )
    def _chk_655_demo(g):
        return _demo_check(lambda e: e.get("demo_n065") == 4, "範例 6-5-5 已執行！", "請先執行 6-5-5 的範例儲存格。")
    def _chk_656_demo(g):
        return _demo_check(lambda e: e.get("demo_n6") == 4 and e.get("demo_prcnt") == 6, "範例 6-5-6 已執行！", "請先執行 6-5-6 的範例儲存格。")
    def _chk_657_demo(g):
        return _demo_check(lambda e: e.get("demo_f065") is True and e.get("demo_target_r") == 2 and e.get("demo_target_c") == 2, "範例 6-5-7 已執行！", "請先執行 6-5-7 的範例儲存格。")
    def _chk_658_demo(g):
        return _demo_check(lambda e: e.get("demo_n7") == 5 and e.get("demo_c1") == 5 and e.get("demo_c2") == 25 and e.get("demo_c3") == 125, "範例 6-5-8 已執行！", "請先執行 6-5-8 的範例儲存格。")

    # --- 填空題 ---
    def _chk_651_fill(g):
        c = _latest_cell(cells, lambda c: "tottrnndys" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None:
            return (False, "請在 6-5-1 填空題填入外層 for week 與內層 for day！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("tottrnndys") == 6:
            return (True, "雙重集訓週數與天數走訪 (6 天) 正確！")
        return (False, "請確認 tottrnndys == 6！")

    def _chk_652_fill(g):
        c = _latest_cell(cells, lambda c: "pair_count" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None:
            return (False, "請在 6-5-2 填空題將內層變數更正為 j！")
        ok, out, ns = _run_sandbox(c["tree"])
        if ok and ns.get("pair_count") == 9 and "(1, 3)" in out and "(3, 1)" in out:
            return (True, "內層變數獨立命名 j 配對 9 組正確！")
        return (False, "請確認 pair_count == 9 且輸出 (1, 1) 至 (3, 3)！")

    def _chk_653_fill(g):
        c = _latest_cell(cells, lambda c: _loop_depth(c["tree"]) >= 2 and _has_str_lit(c["tree"], " ") and "cell_sum" in c["unparsed"])
        if c is None:
            return (False, "請在 6-5-3 填空題填入 end=' ' 與 print()！")
        ok, out, _ = _run_sandbox(c["tree"])
        lines = _pattern_lines(out)
        if ok and lines == ["2 3 4", "3 4 5", "4 5 6"]:
            return (True, "矩陣水平輸出與列尾換行正確！")
        return (False, "請確認輸出 3 列 3 欄矩陣！")

    def _chk_654_fill(g):
        c = _latest_cell(cells, lambda c: _loop_depth(c["tree"]) >= 2 and _has_str_lit(c["tree"], "x"))
        if c is None:
            return (False, "請在 6-5-4 填空題填入 1、6 與 print()！")
        ok, out, _ = _run_sandbox(c["tree"])
        lines = _pattern_lines(out)
        if ok and len(lines) == 5 and "5x5=25" in lines[-1]:
            return (True, "1~5 乘法表內層邊界與換行正確！")
        return (False, "請確認輸出完整 5 列乘法表至 5x5=25！")

    def _chk_655_fill(g):
        c = _latest_cell(cells, lambda c: "N065" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None:
            return (False, "請在 6-5-5 填空題填入 row 與 print()！")
        ok, out, _ = _run_sandbox(c["tree"])
        lines = _pattern_lines(out)
        if ok and lines == ["1", "2 2", "3 3 3", "4 4 4 4"]:
            return (True, "同數階梯內層依賴 row 與換行正確！")
        return (False, "請確認輸出 4 列同數階梯三角形！")

    def _chk_656_fill(g):
        c = _latest_cell(cells, lambda c: {"N3", "evnprdprs"} <= c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None:
            return (False, "請在 6-5-6 填空題填入 num_a！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("evnprdprs") == 7:
            return (True, "不重複數對防重複枚舉 (evnprdprs = 7) 正確！")
        return (False, "請確認內層起點為 num_a + 1 且算出 evnprdprs == 7！")

    def _chk_657_fill(g):
        c = _latest_cell(cells, lambda c: "fnd" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None or _count_node(c["tree"], ast.Break) < 2:
            return (False, "請在 6-5-7 填空題填入 True、break 與外層 if fnd: break！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("fnd") is True and ns.get("res_x") == 3 and ns.get("res_y") == 4:
            return (True, "雙重中斷旗標連鎖跳出 (3, 4) 正確！")
        return (False, "請確認算出 res_x=3, res_y=4 且雙層皆 break！")

    def _chk_658_fill(g):
        c = _latest_cell(cells, lambda c: "total_runs" in c["top_names"] and _loop_depth(c["tree"]) >= 3)
        if c is None:
            return (False, "請在 6-5-8 填空題補齊三重迴圈範圍 (1,4) 與 (1,5)！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("total_runs") == 24:
            return (True, "三重迴圈層次與執行次數 (24) 正確！")
        return (False, "請確認 total_runs == 24！")

    # --- 練習題 ---
    def _chk_651_prac(g):
        c = _find_by_tag_or_fallback("保全人員巡邏大樓房間", lambda c: {"tot_flrs", "rms_flr", "insp_cnt"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請使用雙重迴圈走訪樓層與房間並累加 insp_cnt！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"tot_flrs": 2, "rms_flr": 3})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"tot_flrs": 3, "rms_flr": 4})
        if ok1 and ns1.get("insp_cnt") == 6 and ok2 and ns2.get("insp_cnt") == 12:
            return (True, "巡邏大樓房間雙測資通過！")
        return (False, "請確認 (2,3) 得 6、(3,4) 得 12！")

    def _chk_652_prac(g):
        c = _find_by_tag_or_fallback("二維座標乘積篩選", lambda c: {"max_r", "max_c", "threshold", "qlfd_clls"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請使用雙重迴圈統計 r*c >= threshold 的 qlfd_clls！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"max_r": 3, "max_c": 4, "threshold": 6})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"max_r": 2, "max_c": 3, "threshold": 4})
        if ok1 and ns1.get("qlfd_clls") == 5 and ok2 and ns2.get("qlfd_clls") == 2:
            return (True, "二維座標乘積篩選雙測資通過！")
        return (False, "請確認 (3,4,6) 得 5、(2,3,4) 得 2！")

    def _chk_653_prac(g):
        c = _find_by_tag_or_fallback("二維乘積表排版", lambda c: {"R065", "C065", "sum_val065"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請使用雙重迴圈排版乘積矩陣並累加 sum_val065！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"R065": 2, "C065": 3})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"R065": 2, "C065": 2})
        if ok1 and ns1.get("sum_val065") == 18 and ok2 and ns2.get("sum_val065") == 9:
            return (True, "乘積矩陣排版與總和雙測資通過！")
        return (False, "請確認 (2,3) 得 18、(2,2) 得 9！")

    def _chk_654_prac(g):
        c = _find_by_tag_or_fallback("餘數矩陣排版", lambda c: {"R1", "C1", "zero_count"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請排版 row_a % col_b 矩陣並統計餘數為 0 之 zero_count！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"R1": 3, "C1": 3})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"R1": 2, "C1": 4})
        if ok1 and ns1.get("zero_count") == 5 and ok2 and ns2.get("zero_count") == 3:
            return (True, "餘數矩陣與整除次數雙測資通過！")
        return (False, "請確認 (3,3) 得 5、(2,4) 得 3！")

    def _chk_655_prac(g):
        c = _find_by_tag_or_fallback("階梯數列總和計算", lambda c: {"N1", "grnd_tot"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請使用階梯雙重迴圈累加總和至 grnd_tot！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"N1": 3})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"N1": 4})
        if ok1 and ns1.get("grnd_tot") == 10 and ok2 and ns2.get("grnd_tot") == 20:
            return (True, "階梯數列總和雙測資通過！")
        return (False, "請確認 N1=3 得 10、N1=4 得 20！")

    def _chk_656_prac(g):
        c = _find_by_tag_or_fallback("目標和兩數匹配", lambda c: {"tg065", "mtch_cnt"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請枚舉 1<=i<j<=10 統計 i+j==tg065 的 mtch_cnt！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"tg065": 10})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"tg065": 17})
        if ok1 and ns1.get("mtch_cnt") == 4 and ok2 and ns2.get("mtch_cnt") == 2:
            return (True, "目標和兩數匹配雙測資通過！")
        return (False, "請確認 tg065=10 得 4、tg065=17 得 2！")

    def _chk_657_prac(g):
        c = _find_by_tag_or_fallback("二維搜尋目標和與步數統計", lambda c: {"target_sum", "stps065", "fnd065"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2 or _count_node(c["tree"], ast.Break) < 2:
            return (False, "請使用雙重迴圈與旗標連鎖 break 搜尋 target_sum！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"target_sum": 5})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"target_sum": 7})
        if ok1 and ns1.get("stps065") == 4 and ok2 and ns2.get("stps065") == 6:
            return (True, "二維搜尋目標和連鎖跳出雙測資通過！")
        return (False, "請確認 target_sum=5 得 4 步、7 得 6 步！")

    def _chk_658_prac(g):
        c = _find_by_tag_or_fallback("三角形三邊長整數解枚舉", lambda c: {"P", "vld_trng"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 3:
            return (False, "請使用三重迴圈枚舉合法三角形組合數 vld_trng！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"P": 12})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"P": 15})
        if ok1 and ns1.get("vld_trng") == 3 and ok2 and ns2.get("vld_trng") == 7:
            return (True, "三角形三邊長枚舉雙測資通過！")
        return (False, "請確認 P=12 得 3、P=15 得 7！")

    # --- 挑戰題 ---
    def _chk_651_chal(g):
        c = _find_by_tag_or_fallback("籃球投籃自主訓練", lambda c: {"num_sets", "shts_set", "sc065"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請使用雙重迴圈模擬投籃訓練並計算 tot_shts, hits, sc065！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"num_sets": 3, "shts_set": 5})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"num_sets": 2, "shts_set": 4})
        if ok1 and ns1.get("tot_shts") == 15 and ns1.get("hits") == 8 and ns1.get("sc065") == 16 and ok2 and ns2.get("tot_shts") == 8 and ns2.get("hits") == 4 and ns2.get("sc065") == 8:
            return (True, "投籃訓練條件結算雙測資通過！")
        return (False, "請確認 (3,5) 得 (15,8,16)、(2,4) 得 (8,4,8)！")

    def _chk_652_chal(g):
        c = _find_by_tag_or_fallback("棋盤黑白染色統計", lambda c: {"R", "C", "wht_cnt", "blck_cnt"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請以雙重迴圈統計白格 wht_cnt 與黑格 blck_cnt！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"R": 4, "C": 5})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"R": 3, "C": 3})
        if ok1 and ns1.get("wht_cnt") == 10 and ns1.get("blck_cnt") == 10 and ok2 and ns2.get("wht_cnt") == 5 and ns2.get("blck_cnt") == 4:
            return (True, "棋盤黑白染色統計雙測資通過！")
        return (False, "請確認 (4,5) 得 (10,10)、(3,3) 得 (5,4)！")

    def _chk_653_chal(g):
        c = _find_by_tag_or_fallback("斑馬線條紋矩陣排版", lambda c: {"H", "W", "hash_count"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請排版斑馬線矩陣並統計 '#' 總數 hash_count！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"H": 4, "W": 5})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"H": 2, "W": 3})
        if ok1 and ns1.get("hash_count") == 12 and ok2 and ns2.get("hash_count") == 4:
            return (True, "斑馬線條紋矩陣雙測資通過！")
        return (False, "請確認 (4,5) 得 12、(2,3) 得 4！")

    def _chk_654_chal(g):
        c = _find_by_tag_or_fallback("加法方陣與對角線元素和", lambda c: {"N", "totmatsum", "diag_sum"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請計算加法方陣總和 totmatsum 與主對角線和 diag_sum！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"N": 4})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"N": 3})
        if ok1 and ns1.get("totmatsum") == 80 and ns1.get("diag_sum") == 20 and ok2 and ns2.get("totmatsum") == 36 and ns2.get("diag_sum") == 12:
            return (True, "加法方陣與對角線和雙測資通過！")
        return (False, "請確認 N=4 得 (80,20)、N=3 得 (36,12)！")

    def _chk_655_chal(g):
        c = _find_by_tag_or_fallback("倒階梯遞減走訪", lambda c: {"N2", "odd_count"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請排版倒階梯圖形並統計奇數出現總次數 odd_count！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"N2": 5})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"N2": 3})
        if ok1 and ns1.get("odd_count") == 9 and ok2 and ns2.get("odd_count") == 4:
            return (True, "倒階梯遞減與奇數統計雙測資通過！")
        return (False, "請確認 N2=5 得 9、N2=3 得 4！")

    def _chk_656_chal(g):
        c = _find_by_tag_or_fallback("畢氏三元數", lambda c: "max_edge" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請以雙重迴圈枚舉畢氏三元組並輸出總組數！")
        def _last_count(out_text):
            for ln in reversed(out_text.splitlines()):
                s = ln.strip()
                if not s or "驗證通過" in s or "挑戰題" in s:
                    continue
                nums = re.findall(r"\d+", s)
                if nums:
                    return nums[-1]
            return None
        ok1, out1, _ = _run_with_overrides(c["tree"], {"max_edge": 20})
        ok2, out2, _ = _run_with_overrides(c["tree"], {"max_edge": 10})
        if ok1 and _last_count(out1) == "6" and ok2 and _last_count(out2) == "2":
            return (True, "畢氏三元組枚舉雙測資通過！")
        return (False, "請確認 max_edge=20 輸出總組數 6、max_edge=10 輸出總組數 2！")

    def _chk_657_chal(g):
        c = _find_by_tag_or_fallback("半質數拆解", lambda c: "N4" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None or _loop_depth(c["tree"]) < 2 or _count_node(c["tree"], ast.Break) < 2:
            return (False, "請使用雙重迴圈與旗標連鎖 break 拆解 N4 = p * q！")
        ok1, out1, _ = _run_with_overrides(c["tree"], {"N4": 77})
        ok2, out2, _ = _run_with_overrides(c["tree"], {"N4": 15})
        if ok1 and "7" in out1 and "11" in out1 and ok2 and "3" in out2 and "5" in out2:
            return (True, "半質數拆解雙測資通過！")
        return (False, "請確認 N4=77 輸出 7 與 11、N4=15 輸出 3 與 5！")

    def _chk_658_chal(g):
        c = _find_by_tag_or_fallback("湊零錢硬幣枚舉", lambda c: {"totamnt065", "coin_ways"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 3:
            return (False, "請使用三重迴圈枚舉硬幣湊錢組合數 coin_ways！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"totamnt065": 25})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"totamnt065": 10})
        if ok1 and ns1.get("coin_ways") == 12 and ok2 and ns2.get("coin_ways") == 4:
            return (True, "湊零錢硬幣枚舉雙測資通過！")
        return (False, "請確認 totamnt065=25 得 12、10 得 4！")

    test_cases = [
        ("6-5-1", "範例題", "執行時鐘分針時針雙重迴圈範例", 4, ("demo_hour", "demo_minute"), _chk_651_demo),
        ("6-5-1", "填空題", "雙重集訓週數與天數走訪 (tottrnndys)", 4, ("tottrnndys",), _chk_651_fill),
        ("6-5-1", "練習題", "巡邏大樓房間二維走訪 (insp_cnt)", 4, ("insp_cnt",), _chk_651_prac),
        ("6-5-1", "挑戰題", "投籃訓練條件得分結算 (tot_shts, sc065)", 4, ("tot_shts", "sc065"), _chk_651_chal),

        ("6-5-2", "範例題", "執行二維座標網格命名範例", 3, ("demo_totpt",), _chk_652_demo),
        ("6-5-2", "填空題", "內層變數獨立命名 (pair_count = 9)", 3, ("pair_count",), _chk_652_fill),
        ("6-5-2", "練習題", "二維座標乘積篩選 (qlfd_clls)", 3, ("qlfd_clls",), _chk_652_prac),
        ("6-5-2", "挑戰題", "西洋棋盤黑白染色統計 (wht_cnt, blck_cnt)", 3, ("wht_cnt", "blck_cnt"), _chk_652_chal),

        ("6-5-3", "範例題", "執行星號矩陣 end 參數範例", 3, ("demo_h", "demo_w"), _chk_653_demo),
        ("6-5-3", "填空題", "矩陣水平輸出與列尾換行", 3, (), _chk_653_fill),
        ("6-5-3", "練習題", "乘積矩陣排版與總和 (sum_val065)", 3, ("sum_val065",), _chk_653_prac),
        ("6-5-3", "挑戰題", "斑馬線條紋矩陣排版 (hash_count)", 3, ("hash_count",), _chk_653_chal),

        ("6-5-4", "範例題", "執行迷你 3x3 乘法表範例", 3, ("demo_i",), _chk_654_demo),
        ("6-5-4", "填空題", "1~5 乘法表內層邊界與換行", 3, (), _chk_654_fill),
        ("6-5-4", "練習題", "取餘數矩陣與整除次數 (zero_count)", 3, ("zero_count",), _chk_654_prac),
        ("6-5-4", "挑戰題", "加法方陣與對角線和 (totmatsum, diag_sum)", 3, ("totmatsum", "diag_sum"), _chk_654_chal),

        ("6-5-5", "範例題", "執行階梯數字三角展開範例", 3, ("demo_n065",), _chk_655_demo),
        ("6-5-5", "填空題", "同數階梯內層上限與換行", 3, (), _chk_655_fill),
        ("6-5-5", "練習題", "階梯數列總和計算 (grnd_tot)", 3, ("grnd_tot",), _chk_655_prac),
        ("6-5-5", "挑戰題", "倒階梯遞減與奇數統計 (odd_count)", 3, ("odd_count",), _chk_655_chal),

        ("6-5-6", "範例題", "執行不重複握手配對範例", 3, ("demo_n6", "demo_prcnt"), _chk_656_demo),
        ("6-5-6", "填空題", "不重複數對防重複枚舉 (evnprdprs)", 3, (), _chk_656_fill),
        ("6-5-6", "練習題", "目標和兩數匹配 (mtch_cnt)", 3, ("mtch_cnt",), _chk_656_prac),
        ("6-5-6", "挑戰題", "畢氏三元組枚舉 (max_edge)", 3, ("max_edge",), _chk_656_chal),

        ("6-5-7", "範例題", "執行旗標連鎖跳出範例", 3, ("demo_f065", "demo_target_r", "demo_target_c"), _chk_657_demo),
        ("6-5-7", "填空題", "雙重中斷旗標連鎖跳出 (fnd)", 3, (), _chk_657_fill),
        ("6-5-7", "練習題", "二維搜尋目標和與步數 (stps065, fnd065)", 3, ("stps065", "fnd065"), _chk_657_prac),
        ("6-5-7", "挑戰題", "半質數拆解密碼鎖 (N4)", 3, ("N4",), _chk_657_chal),

        ("6-5-8", "範例題", "執行三重迴圈運算量範例", 3, ("demo_n7", "demo_c1", "demo_c2", "demo_c3"), _chk_658_demo),
        ("6-5-8", "填空題", "三重座標盒子枚舉次數 (total_runs)", 3, ("total_runs",), _chk_658_fill),
        ("6-5-8", "練習題", "三角形三邊長整數解枚舉 (vld_trng)", 3, ("vld_trng",), _chk_658_prac),
        ("6-5-8", "挑戰題", "湊零錢硬幣枚舉 (coin_ways)", 3, ("coin_ways",), _chk_658_chal),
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
        badge = '🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通雙重與多重巢狀迴圈之時鐘模型，二維矩陣排版與旗標連鎖跳出登峰造極！'
    elif total_score >= 80:
        badge = '🥈 卓越冒險者（銀牌徽章 🥈）—— 表現優異，變數命名嚴謹，階梯依賴與雙變數窮舉架構清晰！'
    elif total_score >= 60:
        badge = '🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目微調排版換行或連鎖旗標！'
    else:
        badge = '🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 6-5：雙重與多重巢狀迴圈（時鐘模型與維度展開） —— 自動評分報告")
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
        "unit": "6-5",
        "unit_title": "雙重與多重巢狀迴圈（時鐘模型與維度展開）",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_6_5.py",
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
auto_grade_unit_6_5()

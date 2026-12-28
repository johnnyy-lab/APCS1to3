# ==============================================================================
# 🧪 《PythAPCS123》單元 8-4：串列統計函數與極值維護 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_8_4.py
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
NOTEBOOK_FILE = "PythAPCS123_8-4_list_statistics_and_extrema.ipynb"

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


def auto_grade_unit_8_4(env=None):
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

    ALL_TAGS = (
        "購物車空滿狀態通報",
        "串列尺寸等級分類器",
        "籃球比賽總分比對儀",
        "高於平均分人數統計器",
        "股市最高價與最低價通報",
        "最高分與次高分",
        "購買力價差篩選器",
        "全距門檻合格名單過濾",
        "跳水大賽選手最終得分計算機",
        "動態人數裁判評分器",
    )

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

    def _has_call_name(tree, name):
        return any(
            isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == name
            for n in ast.walk(tree)
        )

    def _run_sandbox(tree, stdin_text=""):
        lines_iter = iter(stdin_text.splitlines())

        def _fake_input(prompt=""):
            try:
                return next(lines_iter)
            except StopIteration:
                raise EOFError("EOF when reading a line")

        buf = io.StringIO()
        old_stdout = sys.stdout
        old_stdin = sys.stdin
        ns = {"__name__": "__main__", "input": _fake_input}
        try:
            sys.stdout = buf
            sys.stdin = io.StringIO(stdin_text)
            exec(compile(tree, "<student>", "exec"), ns, ns)
            return True, buf.getvalue(), ns
        except Exception:
            return False, buf.getvalue(), ns
        finally:
            sys.stdout = old_stdout
            sys.stdin = old_stdin

    def _run_with_overrides(tree, overrides):
        t = copy.deepcopy(tree)
        replaced = set()
        new_body = []
        for stmt in t.body:
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                nm = stmt.targets[0].id
                if nm in overrides and nm not in replaced:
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
            new_body.append(stmt)
        t.body = new_body
        ast.fix_missing_locations(t)
        return _run_sandbox(t)

    def _demo_check(names, value_check, ok_msg, fail_msg):
        if value_check(env):
            return (True, ok_msg)
        c = _latest_cell(cells, lambda c: names <= c["top_names"], include_demo=True)
        if c is not None:
            ok, _, ns = _run_sandbox(c["tree"])
            if ok and value_check(ns):
                return (True, ok_msg)
        return (False, fail_msg)

    # --- 填空題 ---
    def _chk_841_fill(g):
        c = _latest_cell(cells, lambda c: "items" in c["top_names"] and "status" in c["unparsed"])
        if c is not None:
            if not _has_call_name(c["tree"], "len"):
                return (False, "請在 8-4-1 填空題空格填入函數名稱 len！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"items": ["A"]})
            if ok1 and ns1.get("status") == "STOCK ADEQUATE" and ok2 and ns2.get("status") == "RESTOCK NEEDED":
                return (True, "len(items) >= 3 判定庫存狀態成功！")
            return (False, "請在 8-4-1 填空題空格填入函數名稱 len！")
        if env.get("status") == "STOCK ADEQUATE":
            return (True, "len(items) >= 3 判定庫存狀態成功！")
        return (False, "請在 8-4-1 填空題空格填入函數名稱 len！")

    def _chk_842_fill(g):
        c = _latest_cell(cells, lambda c: {"pcktmny084", "tot_mny"} <= c["top_names"])
        if c is not None:
            if not _has_call_name(c["tree"], "sum"):
                return (False, "請在 8-4-2 填空題空格填入函數名稱 sum！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"pcktmny084": [10, 20]})
            if ok1 and ns1.get("tot_mny") == 300 and ok2 and ns2.get("tot_mny") == 30:
                return (True, "sum(pcktmny084) 總和計算完全正確！")
            return (False, "請在 8-4-2 填空題空格填入函數名稱 sum！")
        if env.get("tot_mny") == 300:
            return (True, "sum(pcktmny084) 總和計算完全正確！")
        return (False, "請在 8-4-2 填空題空格填入函數名稱 sum！")

    def _chk_843_fill(g):
        c = _latest_cell(cells, lambda c: {"sc", "top_score", "low_score"} <= c["top_names"])
        if c is not None:
            if not (_has_call_name(c["tree"], "max") and _has_call_name(c["tree"], "min")):
                return (False, "請在 8-4-3 填空題分別填入函數名稱 max 與 min！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"sc": [3, 9, 1]})
            if (ok1 and ns1.get("top_score") == 95 and ns1.get("low_score") == 60
                    and ok2 and ns2.get("top_score") == 9 and ns2.get("low_score") == 1):
                return (True, "max(sc) 與 min(sc) 極值提取成功！")
            return (False, "請在 8-4-3 填空題分別填入函數名稱 max 與 min！")
        if env.get("top_score") == 95 and env.get("low_score") == 60:
            return (True, "max(sc) 與 min(sc) 極值提取成功！")
        return (False, "請在 8-4-3 填空題分別填入函數名稱 max 與 min！")

    def _chk_844_fill(g):
        c = _latest_cell(cells, lambda c: {"prices", "price_diff"} <= c["top_names"])
        if c is not None:
            if not (_has_call_name(c["tree"], "max") and _has_call_name(c["tree"], "min")):
                return (False, "請在 8-4-4 填空題空格分別填入 max 與 min！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"prices": [10, 50, 20]})
            if ok1 and ns1.get("price_diff") == 320 and ok2 and ns2.get("price_diff") == 40:
                return (True, "max(prices) - min(prices) 算式完全正確！")
            return (False, "請在 8-4-4 填空題空格分別填入 max 與 min！")
        if env.get("price_diff") == 320:
            return (True, "max(prices) - min(prices) 算式完全正確！")
        return (False, "請在 8-4-4 填空題空格分別填入 max 與 min！")

    def _chk_845_fill(g):
        c = _latest_cell(cells, lambda c: {"sc084", "core_sum"} <= c["top_names"])
        if c is not None:
            if not (_has_call_name(c["tree"], "sum") and _has_call_name(c["tree"], "max") and _has_call_name(c["tree"], "min")):
                return (False, "請在 8-4-5 填空題依序填入函數 sum, max, min！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"sc084": [1, 5, 7, 10]})
            if ok1 and ns1.get("core_sum") == 175 and ok2 and ns2.get("core_sum") == 12:
                return (True, "sum(sc084) - max(sc084) - min(sc084) 公式正確！")
            return (False, "請在 8-4-5 填空題依序填入函數 sum, max, min！")
        if env.get("core_sum") == 175:
            return (True, "sum(sc084) - max(sc084) - min(sc084) 公式正確！")
        return (False, "請在 8-4-5 填空題依序填入函數 sum, max, min！")

    # --- 練習題 ---
    def _chk_841_prac(g):
        c = _find_by_tag_or_fallback(
            "購物車空滿狀態通報",
            lambda c: _has_str_lit(c["tree"], "CART IS EMPTY") and _has_str_lit(c["tree"], "CART CONTAINS:"),
        )
        if c is None or not _has_call_name(c["tree"], "len"):
            return (False, "請依 len(cart) 判定並輸出 CART IS EMPTY 或 CART CONTAINS: [數量] ITEMS！")
        cases = [("5\n", "CART CONTAINS: 5 ITEMS"), ("0\n", "CART IS EMPTY"), ("1\n", "CART CONTAINS: 1 ITEMS")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "購物車通報輸出不符！")
        return (True, "購物車長度 len(cart) 狀態分支通報完全正確！")

    def _chk_842_prac(g):
        c = _find_by_tag_or_fallback(
            "籃球比賽總分比對儀",
            lambda c: _has_str_lit(c["tree"], "HOST WINS") and _has_str_lit(c["tree"], "GUEST WINS"),
        )
        if c is None or not _has_call_name(c["tree"], "sum"):
            return (False, "請使用 sum(host) 與 sum(guest) 比對兩隊總分並輸出勝負結果！")
        cases = [
            ("25\n20\n28\n30\n20\n22\n18\n25\n", "HOST WINS 18"),
            ("10\n10\n10\n10\n10\n10\n10\n10\n", "TIE"),
            ("10\n10\n10\n10\n15\n15\n15\n15\n", "GUEST WINS 20"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "比賽總分比對不符（HOST WINS [差值] / GUEST WINS [差值] / TIE）！")
        return (True, "兩隊四節總分 sum() 比對與差值勝負判定完全正確！")

    def _chk_843_prac(g):
        c = _find_by_tag_or_fallback(
            "股市最高價與最低價通報",
            lambda c: _has_str_lit(c["tree"], "Highest:") and _has_str_lit(c["tree"], "Lowest:")
            and not _has_str_lit(c["tree"], "Trimmed Average:"),
        )
        if c is None or not (_has_call_name(c["tree"], "max") and _has_call_name(c["tree"], "min")):
            return (False, "請使用 max() 與 min() 找出最高最低價並輸出 Highest: [高], Lowest: [低]！")
        cases = [
            ("500\n520\n480\n510\n530\n", "Highest: 530, Lowest: 480"),
            ("100\n100\n100\n99\n101\n", "Highest: 101, Lowest: 99"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            norm = re.sub(r"\s*,\s*", ", ", out.strip())
            if not ok or norm != exp:
                return (False, "股價極值通報輸出不符！")
        return (True, "5 天股價最高最低極值通報輸出完全正確！")

    def _chk_844_prac(g):
        c = _find_by_tag_or_fallback(
            "購買力價差篩選器",
            lambda c: _has_str_lit(c["tree"], "ALERT:") and _has_str_lit(c["tree"], "NORMAL:"),
        )
        if c is None or not (_has_call_name(c["tree"], "max") and _has_call_name(c["tree"], "min") and _has_call_name(c["tree"], "sum")):
            return (False, "請依 max(p)-min(p) 是否 >= 20 輸出 ALERT 或 NORMAL！")
        cases = [
            ("100\n150\n120\n", "ALERT: diff=50, avg=123"),
            ("50\n55\n60\n", "NORMAL: avg=55"),
            ("10\n30\n20\n", "ALERT: diff=20, avg=20"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            norm = re.sub(r"\s*,\s*", ", ", out.strip())
            if not ok or norm != exp:
                return (False, "價差篩選輸出不符（注意 diff >= 20 即為 ALERT！）")
        return (True, "價差波動 >= 20 與平均值 ALERT / NORMAL 判定完全正確！")

    def _chk_845_prac(g):
        c = _find_by_tag_or_fallback(
            "跳水大賽選手最終得分計算機",
            lambda c: _has_str_lit(c["tree"], "Final Score:"),
        )
        if c is None or not (_has_call_name(c["tree"], "sum") and _has_call_name(c["tree"], "max") and _has_call_name(c["tree"], "min")):
            return (False, "請扣除 1 個最高分與 1 個最低分，求剩餘 3 評審平均並輸出 Final Score: [分數]！")
        cases = [
            ("80\n90\n85\n70\n95\n", "Final Score: 85"),
            ("60\n100\n60\n60\n60\n", "Final Score: 60"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "最終得分計算不符（請確認使用整數除法 // 3）！")
        return (True, "扣除最高最低並除以 3 計算最終分數完全正確！")

    # --- 挑戰題 ---
    def _chk_841_chal(g):
        c = _find_by_tag_or_fallback(
            "串列尺寸等級分類器",
            lambda c: _has_str_lit(c["tree"], "LEVEL:"),
        )
        if c is None or not _has_call_name(c["tree"], "len"):
            return (False, "請使用 len() 依題意劃分 NONE, SMALL, MEDIUM, LARGE 四種等級輸出！")
        cases = [
            ("0\n", "LEVEL: NONE"),
            ("5\n", "LEVEL: SMALL (5)"),
            ("8\n", "LEVEL: MEDIUM (8)"),
            ("11\n", "LEVEL: LARGE (11)"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "串列等級分類不符（0→NONE, 1~5→SMALL, 6~10→MEDIUM, >10→LARGE）！")
        return (True, "串列長度四級別門檻分類完全正確！")

    def _chk_842_chal(g):
        c = _find_by_tag_or_fallback(
            "高於平均分人數統計器",
            lambda c: _has_str_lit(c["tree"], "Average:") and _has_str_lit(c["tree"], "Above count:"),
        )
        if c is None or not (_has_call_name(c["tree"], "sum") and _has_node(c["tree"], (ast.For, ast.While, ast.GeneratorExp, ast.ListComp))):
            return (False, "請計算整數平均值並以迴圈統計「嚴格大於」平均人數，依格式印出！")
        cases = [
            ("3\n40\n80\n90\n", "Average: 70, Above count: 2"),
            ("4\n60\n60\n60\n60\n", "Average: 60, Above count: 0"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            norm = re.sub(r"\s*,\s*", ", ", out.strip())
            if not ok or norm != exp:
                return (False, "平均與高於平均人數輸出不符（注意需「嚴格大於 >」，等於不算）！")
        return (True, "平均計算與高於平均人數走訪統計完全正確！")

    def _chk_843_chal(g):
        c = _find_by_tag_or_fallback(
            "最高分與次高分",
            lambda c: _has_str_lit(c["tree"], "Champion:") and _has_str_lit(c["tree"], "Runner-up:"),
        )
        if c is None or not _has_call_name(c["tree"], "max"):
            return (False, "請找出最高分 champion 與次高分 runner_up，輸出 Champion: [冠], Runner-up: [亞]！")
        cases = [
            ("70\n95\n88\n60\n", "Champion: 95, Runner-up: 88"),
            ("10\n50\n30\n40\n", "Champion: 50, Runner-up: 40"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            norm = re.sub(r"\s*,\s*", ", ", out.strip())
            if not ok or norm != exp:
                return (False, "冠軍與亞軍輸出不符！")
        return (True, "冠軍與亞軍兩階段極值定位輸出完全正確！")

    def _chk_844_chal(g):
        c = _find_by_tag_or_fallback(
            "全距門檻合格名單過濾",
            lambda c: _has_str_lit(c["tree"], "PASS:") and _has_str_lit(c["tree"], "FAIL:"),
        )
        if c is None or not (_has_call_name(c["tree"], "max") and _has_call_name(c["tree"], "min")):
            return (False, "請計算數列全距 diff，比對是否 <= 門檻 D 並輸出 PASS / FAIL / EMPTY LIST！")
        cases = [
            ("15\n3\n10\n22\n18\n", "PASS: 12"),
            ("10\n3\n10\n25\n18\n", "FAIL: 15"),
            ("10\n0\n", "EMPTY LIST"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "全距門檻過濾輸出不符（含 qty084==0 時印 EMPTY LIST）！")
        return (True, "全距門檻 D 與數列價差 PASS / FAIL 判斷完全正確！")

    def _chk_845_chal(g):
        c = _find_by_tag_or_fallback(
            "動態人數裁判評分器",
            lambda c: _has_str_lit(c["tree"], "Trimmed Average:"),
        )
        if c is None or not (_has_call_name(c["tree"], "sum") and _has_call_name(c["tree"], "max") and _has_call_name(c["tree"], "min")):
            return (False, "請通報 Highest、Lowest 與扣除兩極值後的 Trimmed Average！")
        cases = [
            ("5\n80\n90\n85\n70\n95\n", ["Highest: 95", "Lowest: 70", "Trimmed Average: 85"]),
            ("6\n10\n20\n30\n40\n50\n100\n", ["Highest: 100", "Lowest: 10", "Trimmed Average: 35"]),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            if not ok or lines != exp:
                return (False, "動態裁判評分輸出不符，請確認三行格式與整數除法 // (n - 2)！")
        return (True, "動態人數裁判評分去頭去尾平均計算完全正確！")

    test_cases = [
        # 8-4-1
        ("8-4-1", "範例題", "len() 測量串列長度範例 (demo_stu, demo_ebox)", 5, ("demo_stu", "demo_ebox"),
         lambda g: _demo_check(
             {"demo_stu", "demo_ebox"},
             lambda ns: ns.get("demo_stu") == ["Alice", "Bob", "Charlie", "David"] and ns.get("demo_ebox") == [],
             "已成功執行 8-4-1 範例程式！",
             "請點擊 8-4-1 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-4-1", "填空題", "呼叫 len(items) 檢查安全庫存 (status)", 5, ("status",), _chk_841_fill),
        ("8-4-1", "練習題", "購物車空滿狀態通報 (CART IS EMPTY / CONTAINS)", 5, (), _chk_841_prac),
        ("8-4-1", "挑戰題", "串列尺寸等級分類器 (LEVEL: ...)", 5, (), _chk_841_chal),

        # 8-4-2
        ("8-4-2", "範例題", "sum() 總和與平均範例 (demo_totsc, demo_iavg, demo_esum)", 5, ("demo_totsc", "demo_iavg", "demo_esum"),
         lambda g: _demo_check(
             {"demo_totsc", "demo_iavg", "demo_esum"},
             lambda ns: ns.get("demo_totsc") == 445 and ns.get("demo_iavg") == 89 and ns.get("demo_esum") == 0,
             "已成功執行 8-4-2 範例程式！",
             "請點擊 8-4-2 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-4-2", "填空題", "呼叫 sum(pcktmny084) 計算總金額 (tot_mny)", 5, ("tot_mny",), _chk_842_fill),
        ("8-4-2", "練習題", "籃球比賽總分比對儀 (sum(host) vs sum(guest))", 5, (), _chk_842_prac),
        ("8-4-2", "挑戰題", "高於平均分人數統計器 (sum // n)", 5, (), _chk_842_chal),

        # 8-4-3
        ("8-4-3", "範例題", "max() 與 min() 極值範例 (demo_max_h, demo_min_h)", 5, ("demo_max_h", "demo_min_h"),
         lambda g: _demo_check(
             {"demo_max_h", "demo_min_h"},
             lambda ns: ns.get("demo_max_h") == 191 and ns.get("demo_min_h") == 158,
             "已成功執行 8-4-3 範例程式！",
             "請點擊 8-4-3 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-4-3", "填空題", "呼叫 max 與 min 鎖定極值 (sc → top_score, low_score)", 5, ("top_score", "low_score"), _chk_843_fill),
        ("8-4-3", "練習題", "股市最高價與最低價通報 (Highest 與 Lowest)", 5, (), _chk_843_prac),
        ("8-4-3", "挑戰題", "最高分與次高分 (top_four)", 5, (), _chk_843_chal),

        # 8-4-4
        ("8-4-4", "範例題", "max-min 全距範例 (demo_diff, demo_edt)", 5, ("demo_diff", "demo_edt"),
         lambda g: _demo_check(
             {"demo_diff", "demo_edt"},
             lambda ns: ns.get("demo_diff") == 13 and ns.get("demo_edt") == [],
             "已成功執行 8-4-4 範例程式！",
             "請點擊 8-4-4 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-4-4", "填空題", "全距價差計算 max(prices) - min(prices)", 5, ("price_diff",), _chk_844_fill),
        ("8-4-4", "練習題", "購買力價差篩選器 (APCS f605 核心邏輯)", 5, (), _chk_844_prac),
        ("8-4-4", "挑戰題", "全距門檻合格名單過濾 (diff <= D)", 5, (), _chk_844_chal),

        # 8-4-5
        ("8-4-5", "範例題", "去頭去尾裁判評分範例 (demo_tsum, demo_fnlsc)", 5, ("demo_tsum", "demo_fnlsc"),
         lambda g: _demo_check(
             {"demo_tsum", "demo_fnlsc"},
             lambda ns: ns.get("demo_tsum") == 263 and ns.get("demo_fnlsc") == 87,
             "已成功執行 8-4-5 範例程式！",
             "請點擊 8-4-5 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-4-5", "填空題", "極值剔除加總 sum - max - min (sc084 → core_sum)", 5, ("core_sum",), _chk_845_fill),
        ("8-4-5", "練習題", "跳水大賽選手最終得分計算機 (去除最高最低 // 3)", 5, (), _chk_845_prac),
        ("8-4-5", "挑戰題", "動態裁判評分器 (通用除以 len - 2)", 5, (), _chk_845_chal),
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
        badge = '🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 len()、sum()、max()、min() 四大統計神器與去極值演算法，數據分析戰神！'
    elif total_score >= 80:
        badge = '🥈 卓越冒險者（銀牌徽章 🥈）—— 表現優異，串列統計與極值篩選邏輯精準敏銳！'
    elif total_score >= 60:
        badge = '🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目微調全距運算與整數平均！'
    else:
        badge = '🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 8-4：串列統計函數與極值維護 —— 自動評分報告")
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
        "unit": "8-4",
        "unit_title": "串列統計函數與極值維護",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_8_4.py",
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
auto_grade_unit_8_4()

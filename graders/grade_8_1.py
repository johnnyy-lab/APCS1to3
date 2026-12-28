# ==============================================================================
# 🧪 《PythAPCS123》單元 8-1：串列建立、正負索引與解包輸出 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_8_1.py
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
NOTEBOOK_FILE = "PythAPCS123_8-1_list_creation_indexing_and_unpacking.ipynb"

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


def auto_grade_unit_8_1(env=None):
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

    ALL_TAGS = (
        "每日氣溫紀錄儀",
        "購物車明細打包機",
        "賽車冠亞季軍與殿軍通報",
        "五邊形周長計算器",
        "首尾元素對調器",
        "負數歸零淨化器",
        "點名出缺席登記簿",
        "骰子點數計數器",
        "幸運號碼公布機",
        "陣列平移輪替輸出",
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

    def _has_sub_assign(tree):
        for n in ast.walk(tree):
            if isinstance(n, ast.Assign):
                for t in n.targets:
                    if isinstance(t, ast.Subscript):
                        return True
                    if isinstance(t, (ast.Tuple, ast.List)) and any(isinstance(e, ast.Subscript) for e in t.elts):
                        return True
            elif isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Subscript):
                return True
        return False

    def _has_mult(tree):
        return any(isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mult) for n in ast.walk(tree))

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
    def _chk_811_fill(g):
        c = _latest_cell(cells, lambda c: "numbers" in c["top_names"] and not _has_node(c["tree"], (ast.For, ast.While)))
        if c is not None:
            ok, _, ns = _run_sandbox(c["tree"])
            if ok and isinstance(ns.get("numbers"), list) and ns.get("numbers") == [10, 20, 30]:
                return (True, "方括號串列宣告完全正確！")
            return (False, "請在 8-1-1 填空題空格填入方括號 [ ] 並包裹 10, 20, 30！")
        if isinstance(env.get("numbers"), list) and env.get("numbers") == [10, 20, 30]:
            return (True, "方括號串列宣告完全正確！")
        return (False, "請在 8-1-1 填空題空格填入方括號 [ ] 並包裹 10, 20, 30！")

    def _chk_812_fill(g):
        c = _latest_cell(cells, lambda c: {"medals", "chmp_mdl"} <= c["top_names"])
        if c is not None:
            if not _has_node(c["tree"], ast.Subscript):
                return (False, "請使用索引值取出 medals 中的 Gold！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"medals": ["A", "B", "WIN"]})
            if ok1 and ns1.get("chmp_mdl") == "Gold" and ok2 and ns2.get("chmp_mdl") == "WIN":
                return (True, "成功透過索引取出 'Gold' 獎牌！")
            return (False, "請在 8-1-2 填空題中括號內填入 2 或 -1 取出 Gold！")
        if env.get("chmp_mdl") == "Gold":
            return (True, "成功透過索引取出 'Gold' 獎牌！")
        return (False, "請在 8-1-2 填空題中括號內填入 2 或 -1 取出 Gold！")

    def _chk_813_fill(g):
        c = _latest_cell(cells, lambda c: "scores" in c["top_names"] and not _has_node(c["tree"], (ast.For, ast.While)))
        if c is not None:
            if not _has_sub_assign(c["tree"]):
                return (False, "請透過索引賦值 scores[1] = 60 就地修改！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"scores": [10, 20, 30]})
            if ok1 and ns1.get("scores") == [80, 60, 95] and ok2 and ns2.get("scores") == [10, 60, 30]:
                return (True, "成功透過 scores[1] = 60 完成就地修改！")
            return (False, "請在 8-1-3 填空題填入索引 1 與新數值 60！")
        if env.get("scores") == [80, 60, 95]:
            return (True, "成功透過 scores[1] = 60 完成就地修改！")
        return (False, "請在 8-1-3 填空題填入索引 1 與新數值 60！")

    def _chk_814_fill(g):
        c = _latest_cell(cells, lambda c: "slots" in c["top_names"])
        if c is not None:
            if not _has_mult(c["tree"]):
                return (False, "請使用串列乘法 [0] * 8 建立串列 slots！")
            ok, _, ns = _run_sandbox(c["tree"])
            if ok and ns.get("slots") == [0] * 8:
                return (True, "串列乘法 [0] * 8 建立 8 格串列完全正確！")
            return (False, "請在 8-1-4 填空題空格填入 * 8！")
        if env.get("slots") == [0] * 8:
            return (True, "串列乘法 [0] * 8 建立 8 格串列完全正確！")
        return (False, "請在 8-1-4 填空題空格填入 * 8！")

    def _chk_815_fill(g):
        c = _latest_cell(cells, lambda c: "num_list" in c["top_names"])
        if c is None or not _has_node(c["tree"], ast.Starred):
            return (False, "請在 8-1-5 填空題 num_list 前方填入星號 * 進行解包！")
        ok1, out1, _ = _run_sandbox(c["tree"])
        ok2, out2, _ = _run_with_overrides(c["tree"], {"num_list": [9, 8]})
        if ok1 and out1.strip() == "1 3 5 7" and ok2 and out2.strip() == "9 8":
            return (True, "星號解包 print(*num_list) 填寫完全正確！")
        return (False, "請在 8-1-5 填空題 num_list 前方填入星號 * 進行解包！")

    # --- 練習題 ---
    def _chk_811_prac(g):
        c = _find_by_tag_or_fallback(
            "每日氣溫紀錄儀",
            lambda c: "temps" in c["top_names"] and _has_node(c["tree"], (ast.List, ast.ListComp)),
        )
        if c is None or not _has_node(c["tree"], (ast.List, ast.ListComp)):
            return (False, "請將三個輸入的氣溫數值存入 temps 串列中並印出！")
        cases = [("25\n28\n26\n", "[25, 28, 26]"), ("18\n17\n20\n", "[18, 17, 20]"), ("-5\n0\n5\n", "[-5, 0, 5]")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "氣溫串列輸出不符，請將三個整數打包成 [a, b, c] 並印出！")
        return (True, "每日氣溫串列打包與輸出完全正確！")

    def _chk_812_prac(g):
        c = _find_by_tag_or_fallback(
            "賽車冠亞季軍與殿軍通報",
            lambda c: _has_str_lit(c["tree"], "Champion:") and _has_str_lit(c["tree"], "Last Place:"),
        )
        if c is None:
            return (False, "請建立 racers 串列，以 racers[0] 輸出 Champion，racers[-1] 輸出 Last Place！")
        cases = [
            ("Lightning\nCruz\nJackson\nMater\n", ["Champion: Lightning", "Last Place: Mater"]),
            ("Mario\nLuigi\nPeach\nBowser\n", ["Champion: Mario", "Last Place: Bowser"]),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            if not ok or lines != exp:
                return (False, "冠亞季殿軍輸出不符：第一行 Champion: [第1名]，第二行 Last Place: [最後1名]！")
        return (True, "冠亞季殿軍索引 0 與 -1 通報完全正確！")

    def _chk_813_prac(g):
        c = _find_by_tag_or_fallback(
            "首尾元素對調器",
            lambda c: ("swap_trio" in c["top_names"] and _has_sub_assign(c["tree"]))
            or (_has_sub_assign(c["tree"]) and not _has_node(c["tree"], (ast.For, ast.While))
                and "scores" not in c["top_names"] and "roll_call" not in c["top_names"]
                and not _has_str_lit(c["tree"], "Number 6 count:")),
        )
        if c is None or not _has_sub_assign(c["tree"]):
            return (False, "請讀入 3 個整數存入 swap_trio，將 swap_trio[0] 與 swap_trio[2] 對調後印出！")
        cases = [("10\n20\n30\n", "[30, 20, 10]"), ("99\n50\n11\n", "[11, 50, 99]"), ("1\n2\n3\n", "[3, 2, 1]")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "首尾對調輸出不符，請確認首尾元素交換且中間不變！")
        return (True, "首尾元素單行交換賦值輸出完全正確！")

    def _chk_814_prac(g):
        c = _find_by_tag_or_fallback(
            "點名出缺席登記簿",
            lambda c: ("roll_call" in c["top_names"] and _has_mult(c["tree"]))
            or (_has_mult(c["tree"]) and _has_sub_assign(c["tree"]) and "slots" not in c["top_names"]
                and not _has_str_lit(c["tree"], "Number 6 count:")),
        )
        if c is None or not _has_mult(c["tree"]):
            return (False, "請建立 roll_call = [0] * 5，將輸入的出席隊員位置修改為 1 並印出！")
        cases = [("1\n4\n", "[0, 1, 0, 0, 1]"), ("0\n2\n", "[1, 0, 1, 0, 0]"), ("3\n4\n", "[0, 0, 0, 1, 1]")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "點名登記簿輸出不符，請確認長度為 5 且對應出席索引改為 1！")
        return (True, "點名串列初始 [0] * 5 與出席狀態修改完全正確！")

    def _chk_815_prac(g):
        c = _find_by_tag_or_fallback(
            "幸運號碼公布機",
            lambda c: _has_node(c["tree"], ast.Starred) and _has_str_lit(c["tree"], ","),
        )
        if c is None or not _has_node(c["tree"], ast.Starred):
            return (False, "請讀入 4 個號碼，分別以 print(*lottery) 與 print(*lottery, sep=',') 輸出！")
        cases = [
            ("7\n14\n21\n28\n", ["7 14 21 28", "7,14,21,28"]),
            ("3\n6\n9\n12\n", ["3 6 9 12", "3,6,9,12"]),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            if not ok or lines != exp:
                return (False, "樂透輸出不符：第一行空白分隔、第二行逗號分隔（無空白）！")
        return (True, "樂透號碼星號解包與逗號分隔輸出完全正確！")

    # --- 挑戰題 ---
    def _chk_811_chal(g):
        c = _find_by_tag_or_fallback(
            "購物車明細打包機",
            lambda c: "receipt" in c["top_names"] and _has_mult(c["tree"]),
        )
        if c is None:
            return (False, "請計算總花費 total 並將 item, qty, price, total 打包成 receipt 串列印出！")
        cases = [
            ("Apple\n5\n20\n", "['Apple', 5, 20, 100]"),
            ("Book\n3\n150\n", "['Book', 3, 150, 450]"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "購物車明細輸出不符，格式須為 [商品字串, 數量整數, 單價整數, 總花費整數]！")
        return (True, "四項購物車明細元素打包串列輸出完全正確！")

    def _chk_812_chal(g):
        c = _find_by_tag_or_fallback(
            "五邊形周長計算器",
            lambda c: _has_str_lit(c["tree"], "Perimeter:"),
        )
        if c is None:
            return (False, "請讀入 5 邊長存入 edges 串列，計算周長並輸出 Perimeter: [周長]！")
        cases = [("3\n4\n5\n6\n7\n", "Perimeter: 25"), ("1\n1\n1\n1\n1\n", "Perimeter: 5")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "五邊形周長輸出不符，請確認 format 為 'Perimeter: [總和]'！")
        return (True, "五邊長索引存取與周長總和計算完全正確！")

    def _chk_813_chal(g):
        c = _find_by_tag_or_fallback(
            "負數歸零淨化器",
            lambda c: ("numbers" in c["top_names"] and _has_node(c["tree"], (ast.For, ast.While)))
            or (_has_node(c["tree"], (ast.For, ast.While)) and _has_sub_assign(c["tree"])
                and not _has_str_lit(c["tree"], "Number 6 count:")),
        )
        if c is None or not _has_node(c["tree"], (ast.For, ast.While)):
            return (False, "請使用迴圈走訪 numbers 串列，若小於 0 則將該位置數值修改為 0！")
        cases = [("5\n-3\n8\n-10\n", "[5, 0, 8, 0]"), ("-1\n-2\n0\n7\n", "[0, 0, 0, 7]")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "負數歸零結果不符，請確認負數皆已替換為 0！")
        return (True, "迴圈巡檢與負數歸零淨化完全正確！")

    def _chk_814_chal(g):
        c = _find_by_tag_or_fallback(
            "骰子點數計數器",
            lambda c: _has_str_lit(c["tree"], "Number 6 count:"),
        )
        if c is None or not (_has_mult(c["tree"]) and _has_sub_assign(c["tree"])):
            return (False, "請建立 counts = [0] * 7，統計點數 6 出現次數並依格式印出！")
        cases = [("6\n2\n6\n4\n", "Number 6 count: 2"), ("1\n2\n3\n4\n", "Number 6 count: 0")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "骰子點數 6 計數結果不符，請確認輸出 'Number 6 count: [次數]'！")
        return (True, "長度 7 之次數陣列初始化與次數統計輸出完全正確！")

    def _chk_815_chal(g):
        c = _find_by_tag_or_fallback(
            "陣列平移輪替輸出",
            lambda c: _has_node(c["tree"], ast.Starred)
            and "num_list" not in c["top_names"]
            and not _has_str_lit(c["tree"], ","),
        )
        if c is None or not _has_node(c["tree"], ast.Starred):
            return (False, "請把三個整數存入 rot_three，向右循環平移一位後以 print(*新串列) 印出！")
        cases = [("1\n2\n3\n", "3 1 2"), ("10\n20\n30\n", "30 10 20")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "右移平移輸出不符（例如 1, 2, 3 → 3 1 2）！")
        return (True, "三個元素右移輪替與星號解包輸出完全正確！")

    test_cases = [
        # 8-1-1
        ("8-1-1", "範例題", "串列宣告與型態檢測範例 (demo_sc081, demo_h081, demo_bckp)", 5, ("demo_sc081", "demo_h081", "demo_bckp"),
         lambda g: _demo_check(
             {"demo_sc081", "demo_h081", "demo_bckp"},
             lambda ns: (ns.get("demo_sc081") == [95, 88, 100, 67]
                         and ns.get("demo_h081") == ["Knight", "Archer", "Mage"]
                         and ns.get("demo_bckp") == []),
             "已成功執行 8-1-1 範例程式！",
             "請點擊 8-1-1 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-1-1", "填空題", "方括號串列宣告 numbers = [10, 20, 30]", 5, ("numbers",), _chk_811_fill),
        ("8-1-1", "練習題", "每日氣溫紀錄儀 (temps 串列打包輸出)", 5, (), _chk_811_prac),
        ("8-1-1", "挑戰題", "購物車明細打包機 ([item, qty, price, total])", 5, (), _chk_811_chal),

        # 8-1-2
        ("8-1-2", "範例題", "串列正負索引範例 (demo_fprc, demo_t081, demo_lprc)", 5, ("demo_fprc", "demo_t081", "demo_lprc"),
         lambda g: _demo_check(
             {"demo_fprc", "demo_t081", "demo_lprc"},
             lambda ns: ns.get("demo_fprc") == 50 and ns.get("demo_t081") == 170 and ns.get("demo_lprc") == 30,
             "已成功執行 8-1-2 範例程式！",
             "請點擊 8-1-2 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-1-2", "填空題", "索引存取金牌 chmp_mdl = medals[2 或 -1]", 5, ("chmp_mdl",), _chk_812_fill),
        ("8-1-2", "練習題", "賽車冠亞季軍與殿軍通報 (Champion 與 Last Place)", 5, (), _chk_812_prac),
        ("8-1-2", "挑戰題", "五邊形周長計算器 (edges[0] 到 edges[4] 加總)", 5, (), _chk_812_chal),

        # 8-1-3
        ("8-1-3", "範例題", "串列就地修改與交換範例 (demo_items)", 5, ("demo_items",),
         lambda g: _demo_check(
             {"demo_items"},
             lambda ns: ns.get("demo_items") == ["Excalibur", "Potion", "Shield"],
             "已成功執行 8-1-3 範例程式！",
             "請點擊 8-1-3 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-1-3", "填空題", "索引賦值修改不及格成績 scores[1] = 60", 5, ("scores",), _chk_813_fill),
        ("8-1-3", "練習題", "首尾元素對調器 (swap_trio)", 5, (), _chk_813_prac),
        ("8-1-3", "挑戰題", "負數歸零淨化器 (numbers[i] = 0)", 5, (), _chk_813_chal),

        # 8-1-4
        ("8-1-4", "範例題", "串列乘法初始化範例 (demo_scrb, demo_vstd)", 5, ("demo_scrb", "demo_vstd"),
         lambda g: _demo_check(
             {"demo_scrb", "demo_vstd"},
             lambda ns: (ns.get("demo_scrb") == [10, 0, 25, 0, 0, 99]
                         and ns.get("demo_vstd") == [False, False, False, False]),
             "已成功執行 8-1-4 範例程式！",
             "請點擊 8-1-4 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-1-4", "填空題", "串列乘法快速宣告 slots = [0] * 8", 5, ("slots",), _chk_814_fill),
        ("8-1-4", "練習題", "點名出缺席登記簿 ([0] * 5 出席修改為 1)", 5, (), _chk_814_prac),
        ("8-1-4", "挑戰題", "骰子點數計數器 (counts[pip] += 1 桶子計數法)", 5, (), _chk_814_chal),

        # 8-1-5
        ("8-1-5", "範例題", "星號解包輸出範例 (demo_data)", 5, ("demo_data",),
         lambda g: _demo_check(
             {"demo_data"},
             lambda ns: ns.get("demo_data") == [10, 20, 30, 40, 50],
             "已成功執行 8-1-5 範例程式！",
             "請點擊 8-1-5 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-1-5", "填空題", "星號解包運算子 print(*num_list)", 5, (), _chk_815_fill),
        ("8-1-5", "練習題", "幸運號碼公布機 (print(*lottery) 與 sep=',')", 5, (), _chk_815_prac),
        ("8-1-5", "挑戰題", "陣列平移輪替輸出 (rot_three)", 5, (), _chk_815_chal),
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
        badge = '🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通串列建立、正負索引、就地修改、[0]*n 乘法與 print(*a) 解包，序列神手！'
    elif total_score >= 80:
        badge = '🥈 卓越冒險者（銀牌徽章 🥈）—— 表現優異，串列索引存取與星號解包掌握紮實！'
    elif total_score >= 60:
        badge = '🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目微調索引與初始化乘法！'
    else:
        badge = '🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 8-1：串列建立、正負索引與解包輸出 —— 自動評分報告")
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
        "unit": "8-1",
        "unit_title": "串列建立、正負索引與解包輸出",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_8_1.py",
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
auto_grade_unit_8_1()

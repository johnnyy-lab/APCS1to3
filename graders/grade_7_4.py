# ==============================================================================
# 🧪 《PythAPCS123》單元 7-4：字串索引、長度與走訪 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_7_4.py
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
NOTEBOOK_FILE = "PythAPCS123_7-4_string_indexing_length_and_traversal.ipynb"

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


def auto_grade_unit_7_4(env=None):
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
        "帳號格式長度檢核器",
        "雙單字長度擂台賽",
        "頭尾字元對照器",
        "奇數長度字串之正中央字元抽取",
        "語氣標點辨識器",
        "倒數前二後二組合代碼",
        "首尾字元替換魔術",
        "字母去頭去尾安全殼",
        "奇數位數字加總器",
        "相鄰重複字元探測器",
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

    def _has_neg_index(tree, k):
        for n in ast.walk(tree):
            if isinstance(n, ast.Subscript):
                sl = n.slice
                if (isinstance(sl, ast.UnaryOp) and isinstance(sl.op, ast.USub)
                        and isinstance(sl.operand, ast.Constant) and sl.operand.value == k):
                    return True
                if isinstance(sl, ast.Constant) and sl.value == -k:
                    return True
        return False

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
                    new_stmt = ast.Assign(
                        targets=[ast.Name(id=nm, ctx=ast.Store())],
                        value=ast.Constant(value=overrides[nm]),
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
    def _chk_741_fill(g):
        c = _latest_cell(cells, lambda c: "password" in c["top_names"] and "pwd_status" in c["unparsed"])
        if c is not None:
            if not _has_call_name(c["tree"], "len"):
                return (False, "請在 7-4-1 填空題空格填入函數名稱 len！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"password": "abc"})
            if ok1 and ns1.get("pwd_status") == "Password is strong" and ok2 and ns2.get("pwd_status") == "Password is too short":
                return (True, "len(password) >= 8 長度判斷完全正確！")
            return (False, "請在 7-4-1 填空題空格填入函數名稱 len！")
        if env.get("pwd_status") == "Password is strong":
            return (True, "len(password) >= 8 長度判斷完全正確！")
        return (False, "請在 7-4-1 填空題空格填入函數名稱 len！")

    def _chk_742_fill(g):
        c = _latest_cell(cells, lambda c: {"dna", "first", "last"} <= c["top_names"])
        if c is not None:
            if not _has_node(c["tree"], ast.Subscript):
                return (False, "請使用正向索引取得 dna 的第一個與最後一個字元！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            # 學生填 dna[5] 合法，故只對長度 5 的覆寫驗證 first == 'H'
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"dna": "HELLOW"})
            if (ok1 and ns1.get("first") == "C" and ns1.get("last") == "G"
                    and ok2 and ns2.get("first") == "H" and ns2.get("last") == "W"):
                return (True, "正向索引 0 與末位字元取出成功！")
            return (False, "請在 7-4-2 填空題填入索引 0 與末位索引（5 或 len(dna) - 1）！")
        if env.get("first") == "C" and env.get("last") == "G":
            return (True, "正向索引 0 與末位字元取出成功！")
        return (False, "請在 7-4-2 填空題填入索引 0 與末位索引！")

    def _chk_743_fill(g):
        c = _latest_cell(cells, lambda c: "cheer" in c["top_names"] and "msg" in c["unparsed"])
        if c is not None:
            if not _has_neg_index(c["tree"], 1):
                return (False, "請在 7-4-3 填空題中括號內填入負向索引 -1！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"cheer": "Hello"})
            if (ok1 and ns1.get("msg") == "Ends with exclamation mark"
                    and ok2 and ns2.get("msg") == "No exclamation mark"):
                return (True, "負向索引 -1 鎖定末尾字元成功！")
            return (False, "請在 7-4-3 填空題中括號內填入負向索引 -1！")
        if env.get("msg") == "Ends with exclamation mark":
            return (True, "負向索引 -1 鎖定末尾字元成功！")
        return (False, "請在 7-4-3 填空題中括號內填入負向索引 -1！")

    def _chk_744_fill(g):
        c = _latest_cell(cells, lambda c: {"wrd", "new_word"} <= c["top_names"])
        if c is not None:
            if not (_has_node(c["tree"], ast.Subscript) and _has_node(c["tree"], ast.BinOp)):
                return (False, "請使用索引提取與 + 拼接重構新字串！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"wrd": "Tail"})
            if ok1 and ns1.get("new_word") == "Pain" and ok2 and ns2.get("new_word") == "Pail":
                return (True, "利用索引提取與加法拼接成功重構單字 Pain！")
            return (False, "請在 7-4-4 填空題空格分別填入 1, 2, 3 完成 Pain 拼接！")
        if env.get("new_word") == "Pain":
            return (True, "利用索引提取與加法拼接成功重構單字 Pain！")
        return (False, "請在 7-4-4 填空題空格分別填入 1, 2, 3 完成 Pain 拼接！")

    def _chk_745_fill(g):
        c = _latest_cell(cells, lambda c: {"banana", "count_a"} <= c["top_names"])
        if c is not None:
            if not _has_node(c["tree"], ast.For):
                return (False, "請使用 for ch in banana 直接字元走訪！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"banana": "abba"})
            if ok1 and ns1.get("count_a") == 3 and ok2 and ns2.get("count_a") == 2:
                return (True, "直接字元走訪 for ch in banana 語法完全正確！")
            return (False, "請在 7-4-5 填空題空格填入 in！")
        if env.get("count_a") == 3:
            return (True, "直接字元走訪 for ch in banana 語法完全正確！")
        return (False, "請在 7-4-5 填空題空格填入 in！")

    # --- 練習題 ---
    def _chk_741_prac(g):
        c = _find_by_tag_or_fallback(
            "帳號格式長度檢核器",
            lambda c: _has_str_lit(c["tree"], "VALID") and _has_str_lit(c["tree"], "TOO SHORT"),
        )
        if c is None:
            return (False, "請讀入 username，使用 len() 判斷長度並輸出 VALID、TOO SHORT 或 TOO LONG！")
        cases = [
            ("knight777\n", "VALID"),
            ("abc\n", "TOO SHORT"),
            ("123456\n", "VALID"),
            ("123456789012\n", "VALID"),
            ("1234567890123\n", "TOO LONG"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "帳號長度三區間判定有誤（6～12 含邊界為 VALID，<6 為 TOO SHORT，>12 為 TOO LONG）！")
        return (True, "帳號長度三區間檢驗邏輯完全正確！")

    def _chk_742_prac(g):
        c = _find_by_tag_or_fallback(
            "頭尾字元對照器",
            lambda c: _has_str_lit(c["tree"], "MATCH:") and _has_str_lit(c["tree"], "DIFFERENT:"),
        )
        if c is None:
            return (False, "請取出第一個字元與最後一個字元，相同輸出 MATCH: [字元]，不同輸出 DIFFERENT: [首] vs [尾]！")
        cases = [
            ("level\n", "MATCH: l"),
            ("python\n", "DIFFERENT: p vs n"),
            ("aa\n", "MATCH: a"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "頭尾字元對照輸出不符，請確認 MATCH/DIFFERENT 格式與空白！")
        return (True, "頭尾字元索引取出與比對完全正確！")

    def _chk_743_prac(g):
        c = _find_by_tag_or_fallback(
            "語氣標點辨識器",
            lambda c: _has_str_lit(c["tree"], "QUESTION") and _has_str_lit(c["tree"], "EXCLAMATION"),
        )
        if c is None:
            return (False, "請使用負向索引 sentence[-1] 判定結尾標點並輸出對應語氣！")
        if not _has_neg_index(c["tree"], 1):
            return (False, "本題要求使用負向索引 s[-1] 判斷最後一個字元喔！")
        cases = [
            ("Are you ready?\n", "QUESTION"),
            ("Victory is ours!\n", "EXCLAMATION"),
            ("Done.\n", "STATEMENT"),
            ("Hi\n", "OTHER"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "句末語氣判定不符（?→QUESTION, !→EXCLAMATION, .→STATEMENT, 其他→OTHER）！")
        return (True, "句末標點符號 [-1] 辨識分支完全正確！")

    def _chk_744_prac(g):
        c = _find_by_tag_or_fallback(
            "首尾字元替換魔術",
            lambda c: (_has_node(c["tree"], ast.Subscript)
                       and not _has_node(c["tree"], (ast.For, ast.While))
                       and "password" not in c["top_names"]
                       and "dna" not in c["top_names"]
                       and "cheer" not in c["top_names"]
                       and "wrd" not in c["top_names"]
                       and "banana" not in c["top_names"]
                       and not _has_str_lit(c["tree"], "Center:")
                       and not _has_str_lit(c["tree"], "Code:")
                       and not _has_str_lit(c["tree"], "Core:")
                       and not _has_str_lit(c["tree"], "MATCH:")
                       and not _has_str_lit(c["tree"], "QUESTION")
                       and not _has_str_lit(c["tree"], "FOUND DOUBLE")),
        )
        if c is None:
            return (False, "請讀入 3 字母單字，交換首尾字元位置後印出！")
        cases = [("dog\n", "god"), ("top\n", "pot"), ("cat\n", "tac")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "首尾字元交換輸出不符，請確認首字與末字對調、中間不變！")
        return (True, "3 字母單字首尾字元交換拼接輸出完全正確！")

    def _chk_745_prac(g):
        c = _find_by_tag_or_fallback(
            "奇數位數字加總器",
            lambda c: (_has_node(c["tree"], (ast.For, ast.While))
                       and _has_call_name(c["tree"], "int")
                       and "banana" not in c["top_names"]
                       and not _has_str_lit(c["tree"], "Core:")
                       and not _has_str_lit(c["tree"], "FOUND DOUBLE")),
        )
        if c is None:
            return (False, "請走訪所有奇數索引位置，將字元轉為整數累加求和並輸出！")
        if not _has_node(c["tree"], (ast.For, ast.While)):
            return (False, "本題需使用迴圈走訪奇數索引位置喔！")
        cases = [("13579\n", "10"), ("2468\n", "12"), ("9\n", "0")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "奇數索引數字總和不符（例如 '13579' 的索引 1、3 為 3+7=10）！")
        return (True, "奇數索引走訪與數字轉型累加完全正確！")

    # --- 挑戰題 ---
    def _chk_741_chal(g):
        c = _find_by_tag_or_fallback(
            "雙單字長度擂台賽",
            lambda c: _has_str_lit(c["tree"], "longer by") or _has_str_lit(c["tree"], "Both words have"),
        )
        if c is None:
            return (False, "請比較 w1 與 w2 之 len()，印出長度領先者與字元差數！")
        cases = [
            ("Elephant\nCat\n", "Elephant is longer by 5 chars"),
            ("Hi\nWorld\n", "World is longer by 3 chars"),
            ("Code\nJava\n", "Both words have 4 chars"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "比較結果格式不符，請檢查較長者與等長三種分支！")
        return (True, "雙單字長度比較與差值輸出完全正確！")

    def _chk_742_chal(g):
        c = _find_by_tag_or_fallback(
            "奇數長度字串之正中央字元抽取",
            lambda c: _has_str_lit(c["tree"], "Center:"),
        )
        if c is None:
            return (False, "請以 len(odd74) // 2 計算中間索引，並印出 Center: [中央字元]！")
        if not _has_node(c["tree"], ast.FloorDiv):
            return (False, "本題要求使用整數除法 // 計算中心索引喔！")
        cases = [("radar\n", "Center: d"), ("cat\n", "Center: a"), ("abcdefg\n", "Center: d")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "正中央字元輸出不符，請確認 format 為 'Center: [字元]'！")
        return (True, "整數除法 // 2 中心索引計算與字元提取完全正確！")

    def _chk_743_chal(g):
        c = _find_by_tag_or_fallback(
            "倒數前二後二組合代碼",
            lambda c: _has_str_lit(c["tree"], "Code:"),
        )
        if c is None:
            return (False, "請取出 quad74[0], quad74[1], quad74[-2], quad74[-1] 拼成 4 碼代碼並印出！")
        if not (_has_neg_index(c["tree"], 1) and _has_neg_index(c["tree"], 2)):
            return (False, "本題要求使用負向索引 [-2] 與 [-1] 取出最後兩個字元喔！")
        cases = [("APCS2026\n", "Code: AP26"), ("PYTHON99\n", "Code: PY99")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "組合代碼輸出不符，請確認 format 為 'Code: [前2][後2]'！")
        return (True, "前二 (0, 1) 與後二 (-2, -1) 組合代碼印出完全正確！")

    def _chk_744_chal(g):
        c = _find_by_tag_or_fallback(
            "字母去頭去尾安全殼",
            lambda c: _has_str_lit(c["tree"], "Core:"),
        )
        if c is None:
            return (False, "請以迴圈走訪 1 到 len(core74)-2，組裝中間字串並印出 Core: [核心]！")
        if not _has_node(c["tree"], (ast.For, ast.While)):
            return (False, "本題要求使用迴圈走訪索引 1 到 len(core74)-2 喔！")
        cases = [("[PYTHON]\n", "Core: PYTHON"), ("a123b\n", "Core: 123")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "去頭去尾輸出不符，請確認 format 為 'Core: [中間核心]'！")
        return (True, "去頭去尾迴圈走訪與核心文字組裝完全正確！")

    def _chk_745_chal(g):
        c = _find_by_tag_or_fallback(
            "相鄰重複字元探測器",
            lambda c: _has_str_lit(c["tree"], "FOUND DOUBLE") or _has_str_lit(c["tree"], "ALL UNIQUE CONSECUTIVE"),
        )
        if c is None:
            return (False, "請走訪比較相鄰字元 dup74[i] == dup74[i+1]，輸出判定結果！")
        if not _has_node(c["tree"], (ast.For, ast.While)):
            return (False, "本題需使用迴圈比較相鄰字元喔！")
        cases = [
            ("book\n", "FOUND DOUBLE: o"),
            ("abcdef\n", "ALL UNIQUE CONSECUTIVE"),
            ("abccdd\n", "FOUND DOUBLE: c"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "相鄰重複判定不符（找到第一組即印出 FOUND DOUBLE: [字元] 並中斷）！")
        return (True, "相鄰字元比對與狀態判定完全正確！")

    test_cases = [
        # ----------------------------------------------------------------------
        # 7-4-1 字串長度函數 len() 與邊界守護 (20 分)
        # ----------------------------------------------------------------------
        ("7-4-1", "範例題", "len() 測量字串長度範例 (demo_s1074, demo_dcnt)", 5, ("demo_s1074", "demo_s4074", "demo_dcnt"),
         lambda g: _demo_check(
             {"demo_s1074", "demo_s4074", "demo_dcnt"},
             lambda ns: (ns.get("demo_s1074") == "APCS"
                         and ns.get("demo_s4074") == ""
                         and ns.get("demo_dcnt") == 19),
             "已成功執行 7-4-1 範例程式！",
             "請點擊 7-4-1 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-4-1", "填空題", "字串長度函數 len() 安全長度檢驗 (pwd_status)", 5, ("pwd_status",), _chk_741_fill),

        ("7-4-1", "練習題", "帳號格式長度檢核器 (VALID / TOO SHORT / TOO LONG)", 5, (), _chk_741_prac),

        ("7-4-1", "挑戰題", "雙單字長度擂台賽 (比較 w1 與 w2 長度)", 5, (), _chk_741_chal),

        # ----------------------------------------------------------------------
        # 7-4-2 正向索引（0 到 len-1）與字元提取 (20 分)
        # ----------------------------------------------------------------------
        ("7-4-2", "範例題", "正向索引存取範例 (demo_wrd, demo_n074)", 5, ("demo_wrd", "demo_n074"),
         lambda g: _demo_check(
             {"demo_wrd", "demo_n074"},
             lambda ns: ns.get("demo_wrd") == "PYTHON" and ns.get("demo_n074") == 6,
             "已成功執行 7-4-2 範例程式！",
             "請點擊 7-4-2 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-4-2", "填空題", "首字 dna[0] 與末字正向索引提取 (first, last)", 5, ("first", "last"), _chk_742_fill),

        ("7-4-2", "練習題", "頭尾字元對照器 (MATCH: c vs DIFFERENT: p vs n)", 5, (), _chk_742_prac),

        ("7-4-2", "挑戰題", "奇數長度字串正中央字元抽取 (odd74, Center: d)", 5, (), _chk_742_chal),

        # ----------------------------------------------------------------------
        # 7-4-3 負向索引（-1 到 -len）倒數鎖定 (20 分)
        # ----------------------------------------------------------------------
        ("7-4-3", "範例題", "負向倒數索引範例 (demo_lchr, demo_slst)", 5, ("demo_lchr", "demo_slst"),
         lambda g: _demo_check(
             {"demo_lchr", "demo_slst"},
             lambda ns: ns.get("demo_lchr") == "?" and ns.get("demo_slst") == "e",
             "已成功執行 7-4-3 範例程式！",
             "請點擊 7-4-3 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-4-3", "填空題", "負向倒數末位索引 cheer[-1] (msg)", 5, ("msg",), _chk_743_fill),

        ("7-4-3", "練習題", "語氣標點辨識器 (負向索引 sentence[-1])", 5, (), _chk_743_prac),

        ("7-4-3", "挑戰題", "倒數前二後二組合代碼 (Code: AP26)", 5, (), _chk_743_chal),

        # ----------------------------------------------------------------------
        # 7-4-4 字串不可變性（Immutable）與拼接重建 (20 分)
        # ----------------------------------------------------------------------
        ("7-4-4", "範例題", "字串不可變性重建範例 (demo_orgn, demo_mdfd)", 5, ("demo_orgn", "demo_mdfd"),
         lambda g: _demo_check(
             {"demo_orgn", "demo_mdfd"},
             lambda ns: ns.get("demo_orgn") == "Cat" and ns.get("demo_mdfd") == "Bat",
             "已成功執行 7-4-4 範例程式！",
             "請點擊 7-4-4 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-4-4", "填空題", "新字串拼接重建 (new_word = 'P' + wrd[1] + ...)", 5, ("new_word",), _chk_744_fill),

        ("7-4-4", "練習題", "首尾字元替換魔術 (flip74)", 5, (), _chk_744_prac),

        ("7-4-4", "挑戰題", "字母去頭去尾安全殼 (迴圈走訪 1 到 len-2)", 5, (), _chk_744_chal),

        # ----------------------------------------------------------------------
        # 7-4-5 字串走訪雙模式：直接字元 vs 索引位置 (20 分)
        # ----------------------------------------------------------------------
        ("7-4-5", "範例題", "雙模式走訪字串範例 (demo_tg074)", 5, ("demo_tg074",),
         lambda g: _demo_check(
             {"demo_tg074"},
             lambda ns: ns.get("demo_tg074") == "CODE",
             "已成功執行 7-4-5 範例程式！",
             "請點擊 7-4-5 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-4-5", "填空題", "直接字元走訪計數 (for ch in banana)", 5, ("count_a",), _chk_745_fill),

        ("7-4-5", "練習題", "奇數位數字加總器 (索引走訪 i=1, 3, 5...)", 5, (), _chk_745_prac),

        ("7-4-5", "挑戰題", "相鄰重複字元探測器 (dup74[i] == dup74[i+1])", 5, (), _chk_745_chal),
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
        badge = '🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通字串正負雙向索引、不可變性重建與兩種走訪模式，字串探勘神射手！'
    elif total_score >= 80:
        badge = '🥈 卓越冒險者（銀牌徽章 🥈）—— 表現優異，索引邊界守護與字元走訪思維清晰！'
    elif total_score >= 60:
        badge = '🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目微調索引與走訪步進！'
    else:
        badge = '🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 7-4：字串索引、長度與走訪 —— 自動評分報告")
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
        "unit": "7-4",
        "unit_title": "字串索引、長度與走訪",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_7_4.py",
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
auto_grade_unit_7_4()

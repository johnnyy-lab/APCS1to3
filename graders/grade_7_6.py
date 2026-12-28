# ==============================================================================
# 🧪 《PythAPCS123》單元 7-6：常用字串方法 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_7_6.py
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
NOTEBOOK_FILE = "PythAPCS123_7-6_common_string_methods.ipynb"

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


def auto_grade_unit_7_6(env=None):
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
        "字母母音身分檢查器",
        "安全密碼多重元素檢驗",
        "括號平衡簡易檢查器",
        "多子字串佔比分析器",
        "句子最長單字搜尋器",
        "逐詞反轉印出",
        "關鍵字雷達定位回報器",
        "標籤文字解碼器",
        "不分大小寫單字搜尋器",
        "終極進階迴文檢測器",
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

    def _has_method(tree, names):
        return any(
            isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in names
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
    def _chk_761_fill(g):
        c = _latest_cell(cells, lambda c: {"comment", "verdict"} <= c["top_names"])
        if c is not None:
            if not _has_node(c["tree"], ast.In):
                return (False, "請在 7-6-1 填空題空格填入成員運算子 in！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"comment": "hello"})
            if ok1 and ns1.get("verdict") == "SPAM DETECTED" and ok2 and ns2.get("verdict") == "CLEAN":
                return (True, "成員運算子 in 偵測敏感詞成功！")
            return (False, "請在 7-6-1 填空題空格填入成員運算子 in！")
        if env.get("verdict") == "SPAM DETECTED":
            return (True, "成員運算子 in 偵測敏感詞成功！")
        return (False, "請在 7-6-1 填空題空格填入成員運算子 in！")

    def _chk_762_fill(g):
        c = _latest_cell(cells, lambda c: {"river", "s_count"} <= c["top_names"])
        if c is not None:
            if not _has_method(c["tree"], ("count",)):
                return (False, "請在 7-6-2 填空題空格填入方法名稱 count！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"river": "sssss"})
            if ok1 and ns1.get("s_count") == 4 and ok2 and ns2.get("s_count") == 5:
                return (True, "使用 river.count('s') 成功統計出 4 次！")
            return (False, "請在 7-6-2 填空題空格填入方法名稱 count！")
        if env.get("s_count") == 4:
            return (True, "使用 river.count('s') 成功統計出 4 次！")
        return (False, "請在 7-6-2 填空題空格填入方法名稱 count！")

    def _chk_763_fill(g):
        c = _latest_cell(cells, lambda c: {"motto", "word_count"} <= c["top_names"])
        if c is not None:
            if not _has_method(c["tree"], ("split",)):
                return (False, "請在 7-6-3 填空題空格填入方法名稱 split！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"motto": "a b c"})
            if ok1 and ns1.get("word_count") == 4 and ok2 and ns2.get("word_count") == 3:
                return (True, "使用 motto.split() 完成單字切分與詞數統計！")
            return (False, "請在 7-6-3 填空題空格填入方法名稱 split！")
        if env.get("word_count") == 4:
            return (True, "使用 motto.split() 完成單字切分與詞數統計！")
        return (False, "請在 7-6-3 填空題空格填入方法名稱 split！")

    def _chk_764_fill(g):
        c = _latest_cell(cells, lambda c: "dt_rcrd" in c["top_names"] and "score_str" in c["unparsed"])
        if c is not None:
            if not _has_method(c["tree"], ("find",)):
                return (False, "請在 7-6-4 填空題空格填入方法名稱 find！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"dt_rcrd": "Score:100"})
            ok3, _, ns3 = _run_with_overrides(c["tree"], {"dt_rcrd": "NoColon"})
            if (ok1 and ns1.get("score_str") == "98"
                    and ok2 and ns2.get("score_str") == "100"
                    and ok3 and ns3.get("score_str") == "0"):
                return (True, "使用 .find(':') 定位成功分離數值字串 98！")
            return (False, "請在 7-6-4 填空題空格填入方法名稱 find！")
        if env.get("score_str") == "98":
            return (True, "使用 .find(':') 定位成功分離數值字串 98！")
        return (False, "請在 7-6-4 填空題空格填入方法名稱 find！")

    def _chk_765_fill(g):
        c = _latest_cell(cells, lambda c: "command" in c["top_names"] and "action" in c["unparsed"])
        if c is not None:
            if not _has_method(c["tree"], ("lower",)):
                return (False, "請在 7-6-5 填空題空格填入方法名稱 lower！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"command": "NO"})
            if ok1 and ns1.get("action") == "CONFIRMED" and ok2 and ns2.get("action") == "CANCELLED":
                return (True, "使用 command.lower() 達成不分大小寫比對！")
            return (False, "請在 7-6-5 填空題空格填入方法名稱 lower！")
        if env.get("action") == "CONFIRMED":
            return (True, "使用 command.lower() 達成不分大小寫比對！")
        return (False, "請在 7-6-5 填空題空格填入方法名稱 lower！")

    # --- 練習題 ---
    def _chk_761_prac(g):
        c = _find_by_tag_or_fallback(
            "字母母音身分檢查器",
            lambda c: _has_str_lit(c["tree"], "VOWEL") and _has_str_lit(c["tree"], "CONSONANT"),
        )
        if c is None or not _has_node(c["tree"], ast.In):
            return (False, "請讀入字元 ch，使用 in 檢查是否屬於母音，輸出 VOWEL 或 CONSONANT！")
        cases = [("a\n", "VOWEL"), ("Z\n", "CONSONANT"), ("E\n", "VOWEL"), ("b\n", "CONSONANT")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "母音判定不符（大小寫母音皆須判為 VOWEL，其餘 CONSONANT）！")
        return (True, "母音字元 in 集合比對與判定分支完全正確！")

    def _chk_762_prac(g):
        c = _find_by_tag_or_fallback(
            "括號平衡簡易檢查器",
            lambda c: _has_str_lit(c["tree"], "BALANCED:") and _has_str_lit(c["tree"], "UNBALANCED:"),
        )
        if c is None or not _has_method(c["tree"], ("count",)):
            return (False, "請使用 .count() 統計左括號與右括號數量，輸出平衡報告！")
        cases = [
            ("((x+1)*(y+2))\n", "BALANCED: 3"),
            ("(((a)\n", "UNBALANCED: 3 vs 1"),
            ("a+b\n", "BALANCED: 0"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            norm = re.sub(r"\s*:\s*", ": ", out.strip())
            if not ok or norm != exp:
                return (False, "括號平衡輸出不符（BALANCED: [數量] 或 UNBALANCED: [左] vs [右]）！")
        return (True, "左右括號 count 次數統計與平衡判定完全正確！")

    def _chk_763_prac(g):
        c = _find_by_tag_or_fallback(
            "句子最長單字搜尋器",
            lambda c: _has_str_lit(c["tree"], "Longest:") and _has_str_lit(c["tree"], "Length:"),
        )
        if c is None or not _has_method(c["tree"], ("split",)):
            return (False, "請使用 .split() 切分單字，找出最長單字與長度並輸出！")
        cases = [
            ("The quick brown fox jumps over the lazy dog\n", "Longest: quick, Length: 5"),
            ("Practice makes perfect always\n", "Longest: Practice, Length: 8"),
            ("hi ab cd\n", "Longest: hi, Length: 2"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            norm = re.sub(r"\s*,\s*", ", ", out.strip())
            if not ok or norm != exp:
                return (False, "最長單字輸出不符（相同長度保留最先出現者，格式為 Longest: [字], Length: [長]）！")
        return (True, "split() 單字拆分與最長單字搜尋輸出完全正確！")

    def _chk_764_prac(g):
        c = _find_by_tag_or_fallback(
            "關鍵字雷達定位回報器",
            lambda c: _has_str_lit(c["tree"], "FOUND AT INDEX") and _has_str_lit(c["tree"], "NOT FOUND"),
        )
        if c is None or not _has_method(c["tree"], ("find",)):
            return (False, "請使用 .find() 尋找關鍵字位置，印出 FOUND AT INDEX [位置] 或 NOT FOUND！")
        cases = [
            ("welcome to apcs test\napcs\n", "FOUND AT INDEX 11"),
            ("golden treasure chest\nsilver\n", "NOT FOUND"),
            ("apcs start\napcs\n", "FOUND AT INDEX 0"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "定位回報不符（注意找不到回傳 -1，索引 0 也算找到！）！")
        return (True, "關鍵字 .find() 索引定位與 NOT FOUND 分支完全正確！")

    def _chk_765_prac(g):
        c = _find_by_tag_or_fallback(
            "不分大小寫單字搜尋器",
            lambda c: _has_str_lit(c["tree"], "MATCH FOUND") and _has_str_lit(c["tree"], "NO MATCH"),
        )
        if c is None or not (_has_method(c["tree"], ("lower", "upper", "casefold")) and _has_node(c["tree"], ast.In)):
            return (False, "請以 .lower() 將兩者皆轉小寫後搭配 in 比對，輸出 MATCH FOUND 或 NO MATCH！")
        cases = [
            ("Python Is Super Fun\nsuper\n", "MATCH FOUND"),
            ("Welcome to our school\nCOLLEGE\n", "NO MATCH"),
            ("hello world\nWORLD\n", "MATCH FOUND"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "不分大小寫搜尋輸出不符，請確認兩者皆轉成統一大小寫後再比對！")
        return (True, "全句與關鍵字轉小寫比對完全正確！")

    # --- 挑戰題 ---
    def _chk_761_chal(g):
        c = _find_by_tag_or_fallback(
            "安全密碼多重元素檢驗",
            lambda c: _has_str_lit(c["tree"], "STRONG PASSWORD") and _has_str_lit(c["tree"], "WEAK PASSWORD"),
        )
        if c is None:
            return (False, "請檢驗密碼是否同時包含數字與特殊符號 (!@#$%) 並輸出評估結果！")
        cases = [
            ("pass123!\n", "STRONG PASSWORD"),
            ("pass123\n", "WEAK PASSWORD"),
            ("pass!@#\n", "WEAK PASSWORD"),
            ("password\n", "WEAK PASSWORD"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "密碼強度檢驗有誤：須同時含至少一個數字與一個特殊符號 (!@#$%)！")
        return (True, "數字與特殊符號雙重包含檢驗完全正確！")

    def _chk_762_chal(g):
        c = _find_by_tag_or_fallback(
            "多子字串佔比分析器",
            lambda c: _has_str_lit(c["tree"], "X WINS") and _has_str_lit(c["tree"], "O WINS"),
        )
        if c is None or not _has_method(c["tree"], ("count",)):
            return (False, "請使用 .count() 統計 X 與 O 數量，比較印出勝負結果！")
        cases = [
            ("XXOXOOX\n", "X WINS (X: 4, O: 3)"),
            ("OOXOO\n", "O WINS (O: 4, X: 1)"),
            ("XOXO\n", "TIE (X: 2, O: 2)"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            norm = re.sub(r"\s*,\s*", ", ", out.strip())
            if not ok or norm != exp:
                return (False, "勝負統計輸出不符，請檢查 X WINS (X: a, O: b) / O WINS (O: b, X: a) / TIE (X: a, O: b)！")
        return (True, "X 與 O 出現頻率統計與勝負比對完全正確！")

    def _chk_763_chal(g):
        c = _find_by_tag_or_fallback(
            "逐詞反轉印出",
            lambda c: (_has_method(c["tree"], ("split",))
                       and _has_node(c["tree"], ast.Slice)
                       and not _has_method(c["tree"], ("lower", "upper", "casefold"))),
        )
        if c is None or not (_has_method(c["tree"], ("split",)) and _has_node(c["tree"], ast.Slice)):
            return (False, "請使用 .split() 切出單字，將各單字各自 [::-1] 反轉後以空格分隔輸出！")
        cases = [
            ("I love python\n", "I evol nohtyp"),
            ("APCS 123\n", "SCPA 321"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "逐詞反轉輸出不符，請確認單字順序不變、各自反轉並以空格分隔！")
        return (True, "句子 split 拆分與單字各自 [::-1] 反轉輸出完全正確！")

    def _chk_764_chal(g):
        c = _find_by_tag_or_fallback(
            "標籤文字解碼器",
            lambda c: _has_str_lit(c["tree"], "Tag:") and _has_str_lit(c["tree"], "INVALID TAG"),
        )
        if c is None or not _has_method(c["tree"], ("find",)):
            return (False, "請以 .find() 尋找 '[' 與 ']'，截取中間標籤文字輸出 Tag: [內容] 或 INVALID TAG！")
        cases = [
            ("User[ADMIN]Login\n", "Tag: ADMIN"),
            ("[MESSAGE]\n", "Tag: MESSAGE"),
            ("no bracket\n", "INVALID TAG"),
            ("bad]order[tag\n", "INVALID TAG"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "標籤解碼有誤：須確認左右括號皆存在且 left_pos < right_pos！")
        return (True, "左右方括號定位與標籤文字切片提取完全正確！")

    def _chk_765_chal(g):
        c = _find_by_tag_or_fallback(
            "終極進階迴文檢測器",
            lambda c: _has_str_lit(c["tree"], "PALINDROME:") and _has_str_lit(c["tree"], "NOT PALINDROME"),
        )
        if c is None or not (_has_method(c["tree"], ("lower", "upper", "casefold")) and _has_node(c["tree"], ast.Slice)):
            return (False, "請將句子轉小寫並去除空格後，判定是否為迴文並依格式輸出！")
        cases = [
            ("Race Car\n", "PALINDROME: racecar"),
            ("Was it a car or a cat I saw\n", "PALINDROME: wasitacaroracatisaw"),
            ("Hello World\n", "NOT PALINDROME"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "進階迴文輸出不符（PALINDROME: [去空白小寫] 或 NOT PALINDROME）！")
        return (True, "去空格、轉小寫與 [::-1] 終極迴文檢測設計完全正確！")

    test_cases = [
        # ----------------------------------------------------------------------
        # 7-6-1 子字串存在判定：in 與 not in (20 分)
        # ----------------------------------------------------------------------
        ("7-6-1", "範例題", "in 子字串存在偵測範例 (demo_hpwrf, demo_huppr)", 5, ("demo_hpwrf", "demo_huppr", "demo_lttr"),
         lambda g: _demo_check(
             {"demo_hpwrf", "demo_huppr", "demo_lttr"},
             lambda ns: (ns.get("demo_hpwrf") is True
                         and ns.get("demo_huppr") is False
                         and ns.get("demo_lttr") == "e"),
             "已成功執行 7-6-1 範例程式！",
             "請點擊 7-6-1 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-6-1", "填空題", "成員運算子 in 子字串偵測 (verdict)", 5, ("verdict",), _chk_761_fill),

        ("7-6-1", "練習題", "字母母音身分檢查器 (in 'aeiouAEIOU')", 5, (), _chk_761_prac),

        ("7-6-1", "挑戰題", "安全密碼多重元素檢驗 (數字與特殊符號)", 5, (), _chk_761_chal),

        # ----------------------------------------------------------------------
        # 7-6-2 子字串出現次數統計：.count() (20 分)
        # ----------------------------------------------------------------------
        ("7-6-2", "範例題", ".count() 次數統計範例 (demo_c076, demo_cnt_T)", 5, ("demo_c076", "demo_cnt_T", "demo_p076"),
         lambda g: _demo_check(
             {"demo_c076", "demo_cnt_T", "demo_p076"},
             lambda ns: (ns.get("demo_c076") == 4
                         and ns.get("demo_cnt_T") == 4
                         and ns.get("demo_p076") == "AAAA"),
             "已成功執行 7-6-2 範例程式！",
             "請點擊 7-6-2 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-6-2", "填空題", ".count() 方法次數統計 (s_count)", 5, ("s_count",), _chk_762_fill),

        ("7-6-2", "練習題", "括號平衡簡易檢查器 (.count('(') vs .count(')'))", 5, (), _chk_762_prac),

        ("7-6-2", "挑戰題", "多子字串佔比分析器 (X 與 O 出現勝負判定)", 5, (), _chk_762_chal),

        # ----------------------------------------------------------------------
        # 7-6-3 字串分割成串列：.split() (20 分)
        # ----------------------------------------------------------------------
        ("7-6-3", "範例題", ".split() 字串分割範例 (demo_s076, demo_csvln)", 5, ("demo_s076", "demo_csvln"),
         lambda g: _demo_check(
             {"demo_s076", "demo_csvln"},
             lambda ns: (ns.get("demo_s076") == "Learn Python to   conquer APCS!"
                         and ns.get("demo_csvln") == "Apple,Banana,Grape,Peach"),
             "已成功執行 7-6-3 範例程式！",
             "請點擊 7-6-3 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-6-3", "填空題", ".split() 空白分割與詞數走訪 (word_count)", 5, ("word_count",), _chk_763_fill),

        ("7-6-3", "練習題", "句子最長單字搜尋器 (split() 搭配長度比對)", 5, (), _chk_763_prac),

        ("7-6-3", "挑戰題", "逐詞反轉印出 (split() 各單字 [::-1])", 5, (), _chk_763_chal),

        # ----------------------------------------------------------------------
        # 7-6-4 搜尋子字串索引位置：.find() (20 分)
        # ----------------------------------------------------------------------
        ("7-6-4", "範例題", ".find() 定位與 -1 範例 (demo_atpos, demo_usrn)", 5, ("demo_atpos", "demo_usrn", "demo_nfnd"),
         lambda g: _demo_check(
             {"demo_atpos", "demo_usrn", "demo_nfnd"},
             lambda ns: (ns.get("demo_atpos") == 11
                         and ns.get("demo_usrn") == "student2026"
                         and ns.get("demo_nfnd") == -1),
             "已成功執行 7-6-4 範例程式！",
             "請點擊 7-6-4 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-6-4", "填空題", ".find(':') 冒號定位與數值切片 (score_str)", 5, ("score_str",), _chk_764_fill),

        ("7-6-4", "練習題", "關鍵字雷達定位回報器 (.find(keyword))", 5, (), _chk_764_prac),

        ("7-6-4", "挑戰題", "標籤文字解碼器 (find('[') 與 find(']'))", 5, (), _chk_764_chal),

        # ----------------------------------------------------------------------
        # 7-6-5 大小寫轉換：.lower() 與 .upper() (20 分)
        # ----------------------------------------------------------------------
        ("7-6-5", "範例題", "大小寫轉換範例 (demo_ltxt, demo_utxt)", 5, ("demo_ltxt", "demo_utxt"),
         lambda g: _demo_check(
             {"demo_ltxt", "demo_utxt"},
             lambda ns: (ns.get("demo_ltxt") == "hello, world! apcs 2026."
                         and ns.get("demo_utxt") == "HELLO, WORLD! APCS 2026."),
             "已成功執行 7-6-5 範例程式！",
             "請點擊 7-6-5 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-6-5", "填空題", ".lower() 標準化大小寫比對 (action)", 5, ("action",), _chk_765_fill),

        ("7-6-5", "練習題", "不分大小寫單字搜尋器 (lower() 與 in 比對)", 5, (), _chk_765_prac),

        ("7-6-5", "挑戰題", "終極進階迴文檢測器 (lower + 去除空格 + [::-1])", 5, (), _chk_765_chal),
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
        badge = '🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 in 探測、.count() 統計、.split() 分割、.find() 定位與大小寫標準化，字串百寶箱統帥！'
    elif total_score >= 80:
        badge = '🥈 卓越冒險者（銀牌徽章 🥈）—— 表現優異，核心字串方法靈活調用！'
    elif total_score >= 60:
        badge = '🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目微調方法參數與大小寫邏輯！'
    else:
        badge = '🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 7-6：常用字串方法 —— 自動評分報告")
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
        "unit": "7-6",
        "unit_title": "常用字串方法",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_7_6.py",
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
auto_grade_unit_7_6()

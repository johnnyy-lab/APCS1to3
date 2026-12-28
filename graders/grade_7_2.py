# ==============================================================================
# 🧪 《PythAPCS123》單元 7-2：字串拼接與重複運算 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_7_2.py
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
NOTEBOOK_FILE = "PythAPCS123_7-2_string_concatenation_and_repetition.ipynb"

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


def auto_grade_unit_7_2(env=None):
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
        "奇數星號計算式",
        "郵件地址組裝器",
        "連續字串黏合器",
        "遊戲血條可視化進度條",
        "連續燈泡序列產生器",
        "倒立靠左直角三角形",
        "遊戲存檔標籤生成器",
        "偶數標記拼接器",
        "密碼遮罩產生器",
        "棋盤格子花紋產生器",
        "數字沙漏對稱圖案",
    )

    def _is_tagged_other(cell, own_tag):
        cm = _comment_lines(cell["src"])
        for t in ALL_TAGS:
            if t != own_tag and t in cm:
                return True
        return False

    def _find_by_tag_or_fallback(tag, fallback_pred):
        c = _latest_cell(cells, lambda c: _has_comment(c, tag))
        if c is not None:
            return c
        return _latest_cell(cells, lambda c: not _is_tagged_other(c, tag) and fallback_pred(c))

    def _has_op(tree, op_types):
        for n in ast.walk(tree):
            if isinstance(n, ast.BinOp) and isinstance(n.op, op_types):
                return True
            if isinstance(n, ast.AugAssign) and isinstance(n.op, op_types):
                return True
        return False

    def _has_node(tree, node_types):
        return any(isinstance(n, node_types) for n in ast.walk(tree))

    def _has_call_name(tree, name):
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == name:
                return True
        return False

    def _has_nested_loop(tree):
        for n in ast.walk(tree):
            if isinstance(n, (ast.For, ast.While)):
                for child in n.body:
                    if any(isinstance(sub, (ast.For, ast.While)) for sub in ast.walk(child)):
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

    def _fill_check(cell_pred, val_pred, ast_pred, ok_msg, fail_msg):
        c = _latest_cell(cells, cell_pred)
        if c is not None:
            if ast_pred is not None and not ast_pred(c["tree"]):
                return (False, fail_msg)
            ok, _, ns = _run_sandbox(c["tree"])
            if ok and val_pred(ns):
                return (True, ok_msg)
            return (False, fail_msg)
        if val_pred(env):
            return (True, ok_msg)
        return (False, fail_msg)

    def _chk_725_fill(g):
        c = _find_by_tag_or_fallback(
            "奇數星號計算式",
            lambda c: {"h072", "spaces", "stars"} <= c["top_names"]
            or ("h072" in c["top_names"] and "stars" in c["unparsed"] and "spaces" in c["unparsed"]),
        )
        if c is None:
            return (False, "請在 7-2-5 填空題空格填入奇數算式 2 * i - 1 並執行！")
        if not (_has_node(c["tree"], ast.For) and _has_op(c["tree"], (ast.Mult,))):
            return (False, "請保留 for 迴圈並使用 * 乘法運算子計算星號數量！")
        ok3, out3, _ = _run_with_overrides(c["tree"], {"h072": 3})
        lines3 = [ln.rstrip() for ln in out3.splitlines() if ln.strip()]
        ok4, out4, _ = _run_with_overrides(c["tree"], {"h072": 4})
        lines4 = [ln.rstrip() for ln in out4.splitlines() if ln.strip()]
        if (not ok3 or lines3 != ["  *", " ***", "*****"]
                or not ok4 or lines4 != ["   *", "  ***", " *****", "*******"]):
            return (False, "金字塔輸出不符：請確認星號數為奇數公式（2 * i - 1）且隨 h072 動態變化！")
        return (True, "奇數星號計算式 (2 * i - 1) 填寫完全正確！")

    def _chk_721_prac(g):
        c = _find_by_tag_or_fallback(
            "郵件地址組裝器",
            lambda c: "@" in c["unparsed"] and _has_op(c["tree"], (ast.Add,)),
        )
        if c is None:
            return (False, "請讀入 username 與 domain，以 + 號拼接成 [username]@[domain]！")
        if not _has_op(c["tree"], (ast.Add,)):
            return (False, "本題要求使用字串加法運算子 (+) 拼接喔！")
        cases = [
            ("apcs_student\ntest.edu.tw\n", "apcs_student@test.edu.tw"),
            ("coder123\ngmail.com\n", "coder123@gmail.com"),
            ("alice\norg.tw\n", "alice@org.tw"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "Email 拼接結果不符，請檢查 username + '@' + domain！")
        return (True, "Email 帳號與網域名稱加法拼接完全正確！")

    def _chk_722_prac(g):
        c = _find_by_tag_or_fallback(
            "連續字串黏合器",
            lambda c: '"_"' in c["unparsed"] or "'_'" in c["unparsed"],
        )
        if c is None:
            return (False, "請讀入 glue72 筆單字，使用迴圈與字串變數累加並以底線 '_' 分隔！")
        if not (_has_node(c["tree"], (ast.For, ast.While)) and _has_op(c["tree"], (ast.Add,))):
            return (False, "本題需使用迴圈搭配 +=（或 +）進行字串累加！")
        cases = [
            ("3\nIron\nMan\nSuit\n", "Iron_Man_Suit_"),
            ("2\nSuper\nHero\n", "Super_Hero_"),
            ("4\nA\nB\nC\nD\n", "A_B_C_D_"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "輸出結果不符：每個單字後面都要加上底線 '_' 喔！")
        return (True, "多單字底線分隔累加黏合輸出完全正確！")

    def _str_literals(tree):
        return [
            n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
        ]

    def _chk_723_prac(g):
        c = _find_by_tag_or_fallback(
            "遊戲血條可視化進度條",
            lambda c: (any("#" in s for s in _str_literals(c["tree"]))
                       and any("-" in s for s in _str_literals(c["tree"]))
                       and any("[" in s for s in _str_literals(c["tree"]))),
        )
        if c is None:
            return (False, "請讀入 current_hp 與 max_hp，用 '#' 與 '-' 繪製血條進度條！")
        if not _has_op(c["tree"], (ast.Mult,)):
            return (False, "本題需使用字串乘法 (*) 繪製 '#' 與 '-' 喔！")
        cases = [
            ("4\n10\n", "[####------]"),
            ("8\n8\n", "[########]"),
            ("0\n5\n", "[-----]"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "血條輸出不符：請確認方括號、'#' 次數與 '-' 次數（max_hp - current_hp）！")
        return (True, "現有血量 '#' 與缺損血量 '-' 乘法繪製完全正確！")

    def _chk_724_prac(g):
        c = _find_by_tag_or_fallback(
            "連續燈泡序列產生器",
            lambda c: "<--" in c["unparsed"] and "-->" in c["unparsed"] and "(*)" in c["unparsed"],
        )
        if c is None:
            return (False, "請輸入 k，輸出左右有箭頭且包含 k 組 (*) 的燈串！")
        if not _has_op(c["tree"], (ast.Mult,)):
            return (False, "本題需使用字串乘法 (*) 重複 '(*)' 喔！")
        cases = [
            ("3\n", "<--(*)(*)(*)-->"),
            ("1\n", "<--(*)-->"),
            ("5\n", "<--(*)(*)(*)(*)(*)-->"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "燈泡序列輸出不符：請檢查 '<--' + '(*)' * k + '-->'！")
        return (True, "左右箭頭與 k 組燈泡單元排列完全正確！")

    def _chk_725_prac(g):
        c = _find_by_tag_or_fallback(
            "倒立靠左直角三角形",
            lambda c: ("*" in c["unparsed"]
                       and _has_node(c["tree"], (ast.For, ast.While))
                       and not _has_nested_loop(c["tree"])
                       and _has_op(c["tree"], (ast.Mult,))
                       and "h072" not in c["top_names"]
                       and "spaces" not in c["unparsed"]
                       and "#" not in c["unparsed"]
                       and "<--" not in c["unparsed"]
                       and "[E:" not in c["unparsed"]
                       and "line" not in c["top_names"]
                       and "wave" not in c["top_names"]
                       and "pattern" not in c["top_names"]),
        )
        if c is None:
            return (False, "請輸入 tri72，使用單層迴圈搭配字串乘法印出倒立靠左直角三角形！")
        if not _has_node(c["tree"], (ast.For, ast.While)) or _has_nested_loop(c["tree"]):
            return (False, "本題要求使用「單層迴圈」（不可用巢狀雙層迴圈）搭配字串乘法喔！")
        if not _has_op(c["tree"], (ast.Mult,)):
            return (False, "本題要求使用字串乘法 (*) 產生每行星號喔！")
        cases = [
            ("4\n", ["****", "***", "**", "*"]),
            ("3\n", ["***", "**", "*"]),
            ("1\n", ["*"]),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            lines = [ln.rstrip() for ln in out.splitlines() if ln.strip()]
            if not ok or lines != exp:
                return (False, "倒立直角三角形輸出不符，請確認第一行 tri72 顆、最後一行 1 顆！")
        return (True, "倒立直角三角形星號遞減輸出完全正確！")

    def _chk_721_chal(g):
        c = _find_by_tag_or_fallback(
            "遊戲存檔標籤生成器",
            lambda c: "HP:" in c["unparsed"] and "GOLD:" in c["unparsed"],
        )
        if c is None:
            return (False, "請讀入 title、hp、gold，使用加法拼接成 <title> HP:hp | GOLD:gold！")
        if not _has_op(c["tree"], (ast.Add,)):
            return (False, "本題要求使用字串拼接運算子 (+) 喔！")
        cases = [
            ("Warrior\n100\n500\n", "<Warrior> HP:100 | GOLD:500"),
            ("Mage\n60\n1200\n", "<Mage> HP:60 | GOLD:1200"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "存檔標籤格式不符，請確認輸出為 <title> HP:hp | GOLD:gold！")
        return (True, "遊戲角色屬性字串拼接格式完全正確！")

    def _chk_722_chal(g):
        c = _find_by_tag_or_fallback(
            "偶數標記拼接器",
            lambda c: "[E:" in c["unparsed"] and "[O:" in c["unparsed"],
        )
        if c is None:
            return (False, "請走訪 1 到 mark72，偶數追加 [E:數字]，奇數追加 [O:數字]！")
        if not _has_node(c["tree"], (ast.For, ast.While)):
            return (False, "本題需使用迴圈走訪 1 到 mark72 喔！")
        cases = [
            ("3\n", "[O:1][E:2][O:3]"),
            ("4\n", "[O:1][E:2][O:3][E:4]"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "奇偶標記輸出不符，請檢查偶數為 [E:數字]、奇數為 [O:數字]！")
        return (True, "奇偶數標籤判斷與字串累加完全正確！")

    def _chk_723_chal(g):
        c = _find_by_tag_or_fallback(
            "密碼遮罩產生器",
            lambda c: "Masked:" in c["unparsed"] and "Length:" in c["unparsed"],
        )
        if c is None:
            return (False, "請計算密碼長度，並印出 Masked: 星號遮罩與 Length: 長度！")
        if not (_has_op(c["tree"], (ast.Mult,)) and _has_call_name(c["tree"], "len")):
            return (False, "本題需使用 len(password) 與字串乘法 (*) 產生星號遮罩喔！")
        cases = [
            ("secret123\n", ["Masked: *********", "Length: 9"]),
            ("abc\n", ["Masked: ***", "Length: 3"]),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            if not ok or lines != exp:
                return (False, "輸出格式不符：第一行 Masked: [星號]，第二行 Length: [長度]！")
        return (True, "密碼長度計算與星號遮罩產生完全正確！")

    def _chk_724_chal(g):
        c = _find_by_tag_or_fallback(
            "棋盤格子花紋產生器",
            lambda c: "#." in c["unparsed"] and _has_node(c["tree"], (ast.For, ast.While)),
        )
        if c is None:
            return (False, "請輸入 rows72 與 m，使用迴圈輸出 rows72 行由 m 組 '#.' 組成的棋盤花紋！")
        if not (_has_node(c["tree"], (ast.For, ast.While)) and _has_op(c["tree"], (ast.Mult,))):
            return (False, "本題需使用迴圈與字串乘法 (*) 輸出棋盤花紋喔！")
        cases = [
            ("3\n4\n", ["#.#.#.#.", "#.#.#.#.", "#.#.#.#."]),
            ("2\n1\n", ["#.", "#."]),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            lines = [ln.rstrip() for ln in out.splitlines() if ln.strip()]
            if not ok or lines != exp:
                return (False, "棋盤輸出不符，請確認共 rows72 行、每行 m 組 '#.'！")
        return (True, "棋盤 pattern 單元乘法與多行迴圈輸出完全正確！")

    def _chk_725_chal(g):
        c = _find_by_tag_or_fallback(
            "數字沙漏對稱圖案",
            lambda c: "#" in c["unparsed"] and _has_node(c["tree"], (ast.For, ast.While)) and not ("#." in c["unparsed"]),
        )
        if c is None:
            return (False, "請輸入奇數 n，以字串乘法與迴圈印出對稱沙漏圖形！")
        if not (_has_node(c["tree"], (ast.For, ast.While)) and _has_op(c["tree"], (ast.Mult,))):
            return (False, "本題需使用迴圈與字串乘法 (*) 輸出對稱沙漏喔！")
        cases = [
            ("5\n", ["#####", " ###", "  #", " ###", "#####"]),
            ("3\n", ["###", " #", "###"]),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            lines = [ln.rstrip() for ln in out.splitlines() if ln.strip()]
            if not ok or lines != exp:
                return (False, "沙漏圖形不符：請確認奇數寬度縮排與對稱展開（例如 n=5 中間行前有 2 個空白）！")
        return (True, "對稱沙漏圖形空白縮排與展開設計完全正確！")

    test_cases = [
        # ----------------------------------------------------------------------
        # 7-2-1 加法拼接運算子 (+) 與型態轉型 str() (20 分)
        # ----------------------------------------------------------------------
        ("7-2-1", "範例題", "字串加法與 str() 轉型範例 (demo_cmbn, demo_info)", 5, ("demo_cmbn", "demo_info"),
         lambda g: _demo_check(
             {"demo_cmbn", "demo_info"},
             lambda ns: ns.get("demo_cmbn") == "Magic Stone" and ns.get("demo_info") == "Hero (Lv.25)",
             "已成功執行 7-2-1 範例程式！",
             "請點擊 7-2-1 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-2-1", "填空題", "商品標價安全字串加法拼接 (price_tag)", 5, ("price_tag",),
         lambda g: _fill_check(
             lambda c: "price_tag" in c["top_names"],
             lambda ns: ns.get("price_tag") == "Apple: $30",
             lambda t: _has_op(t, (ast.Add,)) and _has_call_name(t, "str"),
             "字串加法拼接與 str(item_price) 轉型成功！",
             "請在 7-2-1 填空題空格填入 + 號與 str(item_price)！"
         )),

        ("7-2-1", "練習題", "郵件地址拼接器 (username + '@' + domain)", 5, (), _chk_721_prac),

        ("7-2-1", "挑戰題", "遊戲存檔標籤生成器 (<title> HP:hp | GOLD:gold)", 5, (), _chk_721_chal),

        # ----------------------------------------------------------------------
        # 7-2-2 空字串初始化與 += 迴圈累加 (20 分)
        # ----------------------------------------------------------------------
        ("7-2-2", "範例題", "複合賦值 += 累加範例 (demo_story)", 5, ("demo_story",),
         lambda g: _demo_check(
             {"demo_story"},
             lambda ns: ns.get("demo_story") == "Once upon a time, a brave coder conquered Python!",
             "已成功執行 7-2-2 範例程式！",
             "請點擊 7-2-2 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-2-2", "填空題", "空字串初始化與 += 迴圈累加 (pattern)", 5, ("pattern",),
         lambda g: _fill_check(
             lambda c: "pattern" in c["top_names"],
             lambda ns: ns.get("pattern") == "1-2-3-",
             lambda t: (_has_node(t, ast.For)
                        and any(isinstance(n, ast.AugAssign) and isinstance(n.op, ast.Add) for n in ast.walk(t))),
             "空字串初始化與 += 數字累加完全正確！",
             '請在 7-2-2 填空題初始化為空字串 "" 並使用 += 累加！'
         )),

        ("7-2-2", "練習題", "連續字串黏合器 (text += word + '_')", 5, (), _chk_722_prac),

        ("7-2-2", "挑戰題", "偶數與奇數標記拼接器 ([E:數字] 與 [O:數字])", 5, (), _chk_722_chal),

        # ----------------------------------------------------------------------
        # 7-2-3 乘法重複運算子 (*) (20 分)
        # ----------------------------------------------------------------------
        ("7-2-3", "範例題", "字串乘法重複範例 (demo_dvdr, demo_cheer, demo_empty)", 5, ("demo_dvdr", "demo_cheer", "demo_empty"),
         lambda g: _demo_check(
             {"demo_dvdr", "demo_cheer", "demo_empty"},
             lambda ns: (ns.get("demo_dvdr") == "=" * 30
                         and ns.get("demo_cheer") == "Go! " * 3
                         and ns.get("demo_empty") == ""),
             "已成功執行 7-2-3 範例程式！",
             "請點擊 7-2-3 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-2-3", "填空題", "星號乘法倍數生成指定長度 (line)", 5, ("line",),
         lambda g: _fill_check(
             lambda c: "line" in c["top_names"],
             lambda ns: ns.get("line") == "**********",
             lambda t: _has_op(t, (ast.Mult,)),
             "字串乘法快速生成 10 顆星號成功！",
             "請在 7-2-3 填空題填入 * 乘法運算子與倍數 10！"
         )),

        ("7-2-3", "練習題", "遊戲血條進度條繪製 ([####------])", 5, (), _chk_723_prac),

        ("7-2-3", "挑戰題", "密碼遮罩產生器 (星號重複 len 次)", 5, (), _chk_723_chal),

        # ----------------------------------------------------------------------
        # 7-2-4 複合運算優先權與小括號 (20 分)
        # ----------------------------------------------------------------------
        ("7-2-4", "範例題", "加法與乘法優先權範例 (demo_pat, demo_noprn, demo_paren)", 5, ("demo_pat", "demo_noprn", "demo_paren"),
         lambda g: _demo_check(
             {"demo_pat", "demo_noprn", "demo_paren"},
             lambda ns: (ns.get("demo_pat") == "[-----]"
                         and ns.get("demo_noprn") == "ABBB"
                         and ns.get("demo_paren") == "ABABAB"),
             "已成功執行 7-2-4 範例程式！",
             "請點擊 7-2-4 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-2-4", "填空題", "小括號強制加法優先於乘法 (wave)", 5, ("wave",),
         lambda g: _fill_check(
             lambda c: "wave" in c["top_names"],
             lambda ns: ns.get("wave") == "~*~~*~~*~",
             lambda t: _has_op(t, (ast.Add,)) and _has_op(t, (ast.Mult,)),
             "小括號強制包裹字串加法優先運算成功！",
             '請在 7-2-4 填空題使用小括號將加法部分包裹：("~" + "*" + "~") * 3！'
         )),

        ("7-2-4", "練習題", "連續燈泡序列產生器 (<--(*)...(*)-->)", 5, (), _chk_724_prac),

        ("7-2-4", "挑戰題", "棋盤格子花紋產生器 (rows72 行 m 組 #.)", 5, (), _chk_724_chal),

        # ----------------------------------------------------------------------
        # 7-2-5 字串乘法在 APCS 幾何圖形之應用 (20 分)
        # ----------------------------------------------------------------------
        ("7-2-5", "範例題", "靠右直角三角形範例 (demo_h072, demo_stars)", 5, ("demo_h072", "demo_stars"),
         lambda g: _demo_check(
             {"demo_h072", "demo_stars"},
             lambda ns: ns.get("demo_h072") == 5 and ns.get("demo_stars") == "*****",
             "已成功執行 7-2-5 範例程式！",
             "請點擊 7-2-5 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-2-5", "填空題", "奇數星號對稱金字塔計算 (2 * i - 1)", 5, (), _chk_725_fill),

        ("7-2-5", "練習題", "倒立靠左直角三角形 (單層迴圈字串乘法)", 5, (), _chk_725_prac),

        ("7-2-5", "挑戰題", "數字沙漏對稱圖案 (# 縮排對稱展開)", 5, (), _chk_725_chal),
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
        badge = '🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通字串加法拼接、+= 迴圈黏接、乘法重複與幾何圖形構造，字符魔術師！'
    elif total_score >= 80:
        badge = '🥈 卓越冒險者（銀牌徽章 🥈）—— 表現優異，字串累加與圖案規律掌握紮實！'
    elif total_score >= 60:
        badge = '🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目微調轉型與運算優先權！'
    else:
        badge = '🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 7-2：字串拼接與重複運算 —— 自動評分報告")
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
        "unit": "7-2",
        "unit_title": "字串拼接與重複運算",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_7_2.py",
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
auto_grade_unit_7_2()

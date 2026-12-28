# ==============================================================================
# 🧪 《PythAPCS123》單元 7-1：字串表示法與跳脫字元 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_7_1.py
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
NOTEBOOK_FILE = "PythAPCS123_7-1_string_representation_and_escape_characters.ipynb"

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


def auto_grade_unit_7_1(env=None):
    import io
    import re
    import textwrap
    import tokenize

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

    def _strip_comments(src):
        out = []
        for ln in src.splitlines():
            if ln.lstrip().startswith("#"):
                continue
            out.append(ln)
        return "\n".join(out)

    def _has_comment(cell, marker):
        return marker in _comment_lines(cell["src"])

    ALL_TAGS = (
        "冒險者公會身份卡",
        "歷史名人名言錄",
        "自動收據生成器",
        "系統路徑與標題產生器",
        "冒險餐館當日菜單排版",
        "城市密碼驗證器",
        "英文日記造句機",
        "倒數計時多行告示牌",
        "屋頂小房子圖案產生器",
        "懸賞通緝令排版器",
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

    def _has_node(tree, node_types):
        return any(isinstance(n, node_types) for n in ast.walk(tree))

    def _run_sandbox(code_or_tree, stdin_text=""):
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
            if isinstance(code_or_tree, str):
                code = compile(code_or_tree, "<student>", "exec")
            else:
                code = compile(code_or_tree, "<student>", "exec")
            exec(code, ns, ns)
            return True, buf.getvalue(), ns
        except Exception:
            return False, buf.getvalue(), ns
        finally:
            sys.stdout = old_stdout
            sys.stdin = old_stdin

    def _has_triple_quote(src):
        fstr_start = getattr(tokenize, "FSTRING_START", -1)
        try:
            for tok in tokenize.generate_tokens(io.StringIO(src).readline):
                if tok.type == tokenize.STRING or tok.type == fstr_start:
                    if '"""' in tok.string or "'''" in tok.string:
                        return True
        except tokenize.TokenError:
            return False
        return False

    def _demo_check(names, value_check, ok_msg, fail_msg):
        if value_check(env):
            return (True, ok_msg)
        c = _latest_cell(cells, lambda c: names <= c["top_names"], include_demo=True)
        if c is not None:
            ok, _, ns = _run_sandbox(c["tree"])
            if ok and value_check(ns):
                return (True, ok_msg)
        return (False, fail_msg)

    def _fill_check(cell_pred, val_pred, ok_msg, fail_msg, src_pred=None):
        c = _latest_cell(cells, cell_pred)
        if c is not None:
            if src_pred is not None and not src_pred(c):
                return (False, fail_msg)
            ok, _, ns = _run_sandbox(c["tree"])
            if ok and val_pred(ns):
                return (True, ok_msg)
            return (False, fail_msg)
        if val_pred(env):
            return (True, ok_msg)
        return (False, fail_msg)

    def _chk_711_prac(g):
        c = _find_by_tag_or_fallback(
            "冒險者公會身份卡",
            lambda c: "Adventurer" in c["unparsed"] and "Rank" in c["unparsed"],
        )
        if c is None:
            return (False, "請讀入 code_name 與 level，並依格式輸出 Adventurer: [代號], Rank: [等級]！")
        cases = [
            ("Leo\n15\n", "Adventurer: Leo, Rank: 15"),
            ("Phoenix\n99\n", "Adventurer: Phoenix, Rank: 99"),
            ("Nova\n7\n", "Adventurer: Nova, Rank: 7"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            norm = re.sub(r"\s*,\s*", ", ", out.strip())
            if not ok or norm != exp:
                return (False, "輸出格式不符：請依輸入動態輸出 Adventurer: [代號], Rank: [等級]！")
        return (True, "冒險者代號與等級輸出格式完全正確！")

    def _chk_712_prac(g):
        c = _find_by_tag_or_fallback(
            "歷史名人名言錄",
            lambda c: "once said" in c["unparsed"] and "Keep moving forward." in c["unparsed"],
        )
        if c is None:
            return (False, '請輸入 speaker 並輸出 [speaker] once said: "Keep moving forward."！')
        for s in ("Walt", "Coach", "Ada"):
            ok, out, _ = _run_sandbox(c["tree"], s + "\n")
            if not ok or out.strip() != f'{s} once said: "Keep moving forward."':
                return (False, '輸出格式不符：請確認 Keep moving forward. 前後有雙引號且隨 speaker 動態輸出！')
        return (True, "名人座右銘雙引號包裹輸出完全正確！")

    def _chk_713_prac(g):
        c = _find_by_tag_or_fallback(
            "自動收據生成器",
            lambda c: "Item:" in c["unparsed"] and "Price:" in c["unparsed"],
        )
        if c is None:
            return (False, "請讀入兩組項目與價格，以 \\n 換行與 \\t 跳格輸出收據清單！")
        cases = [
            ("Bread\n35\nMilk\n50\n", ["Item: Bread\tPrice: 35", "Item: Milk\tPrice: 50"]),
            ("Pen\n20\nNotebook\n45\n", ["Item: Pen\tPrice: 20", "Item: Notebook\tPrice: 45"]),
            ("Apple\n15\nTea\n30\n", ["Item: Apple\tPrice: 15", "Item: Tea\tPrice: 30"]),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            lines = [ln.rstrip("\r") for ln in out.splitlines() if ln != ""]
            if not ok or lines != exp:
                return (False, "輸出格式不符：每行須為 Item: [名稱]\\tPrice: [金額]（需含真實 \\t 跳格）！")
        return (True, "收據項目與價格換行及跳格排版完全正確！")

    def _chk_714_prac(g):
        c = _find_by_tag_or_fallback(
            "系統路徑與標題產生器",
            lambda c: "Projects" in c["unparsed"] and "APCS" in c["unparsed"],
        )
        if c is None:
            return (False, "請讀入 disk 與 filename，組裝 Windows 反斜線路徑並輸出 Status 訊息！")
        cases = [
            ("C\napp.py\n", ["C:\\Projects\\APCS\\app.py", 'Status: File "app.py" is ready!']),
            ("D\nsolver.py\n", ["D:\\Projects\\APCS\\solver.py", 'Status: File "solver.py" is ready!']),
            ("E\ntest.py\n", ["E:\\Projects\\APCS\\test.py", 'Status: File "test.py" is ready!']),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            lines = [ln.rstrip("\r") for ln in out.splitlines() if ln != ""]
            if not ok or lines != exp:
                return (False, '輸出格式不符：第一行需為 [disk]:\\Projects\\APCS\\[filename]，第二行需為 Status: File "[filename]" is ready!！')
        return (True, "Windows 路徑反斜線與雙引號狀態訊息完全正確！")

    def _chk_715_prac(g):
        c = _find_by_tag_or_fallback(
            "冒險餐館當日菜單排版",
            lambda c: "TODAY'S MENU" in c["unparsed"] and "Special:" in c["unparsed"],
        )
        if c is None:
            return (False, "請讀入 dish 與 price，以多行三引號字串輸出 TODAY'S MENU 菜單！")
        if not _has_triple_quote(c["src"]):
            return (False, "本題要求使用三引號（\"\"\" 或 '''）多行字串排版輸出菜單喔！")
        cases = [
            ("Beef Stew\n120\n", ["=== TODAY'S MENU ===", "Special: Beef Stew", "Price: $120", "Have a nice meal!"]),
            ("Mushroom Soup\n85\n", ["=== TODAY'S MENU ===", "Special: Mushroom Soup", "Price: $85", "Have a nice meal!"]),
            ("Roast Duck\n250\n", ["=== TODAY'S MENU ===", "Special: Roast Duck", "Price: $250", "Have a nice meal!"]),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            lines = [ln.rstrip("\r") for ln in out.splitlines()]
            while lines and lines[0] == "":
                lines.pop(0)
            while lines and lines[-1] == "":
                lines.pop()
            if not ok or lines != exp:
                return (False, "菜單輸出內容或行數不符，請檢查標題、Special、Price 與結尾行！")
        return (True, "三引號菜單多行格式排版輸出完全正確！")

    def _chk_711_chal(g):
        c = _find_by_tag_or_fallback(
            "城市密碼驗證器",
            lambda c: "Avalon" in c["unparsed"] and "MagicPass" in c["unparsed"] and "ACCESS" in c["unparsed"],
        )
        if c is None:
            return (False, "請輸入 city 與 password，當 city=='Avalon' 且 password=='MagicPass' 時輸出 ACCESS GRANTED，否則 ACCESS DENIED！")
        cases = [
            ("Avalon\nMagicPass\n", "ACCESS GRANTED"),
            ("Avalon\nWrong\n", "ACCESS DENIED"),
            ("Other\nMagicPass\n", "ACCESS DENIED"),
            ("Other\nWrong\n", "ACCESS DENIED"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "密碼驗證邏輯有誤：必須 city=='Avalon' 且 password=='MagicPass' 才輸出 ACCESS GRANTED，其餘皆 ACCESS DENIED！")
        return (True, "城市與密碼雙重比對條件式完全正確！")

    def _chk_712_chal(g):
        c = _find_by_tag_or_fallback(
            "英文日記造句機",
            lambda c: "Today's weather is" in c["unparsed"] and "I'm feeling" in c["unparsed"],
        )
        if c is None:
            return (False, "請輸入 weather 與 mood，輸出 Today's weather is [weather], and I'm feeling [mood].！")
        for w, m in (("sunny", "happy"), ("rainy", "tired")):
            ok, out, _ = _run_sandbox(c["tree"], f"{w}\n{m}\n")
            norm = re.sub(r"\s*,\s*", ", ", out.strip())
            norm = re.sub(r"\s*\.\s*$", ".", norm)
            exp = f"Today's weather is {w}, and I'm feeling {m}."
            if not ok or norm != exp:
                return (False, "輸出句子不符：請確認 Today's 與 I'm 的單引號及逗號句點正確！")
        return (True, "英文縮寫單引號造句輸出完全正確！")

    def _chk_713_chal(g):
        c = _find_by_tag_or_fallback(
            "倒數計時多行告示牌",
            lambda c: "GO!" in c["unparsed"] and _has_node(c["tree"], (ast.For, ast.While)),
        )
        if c is None:
            return (False, "請使用迴圈由 tick71 倒數至 1，以 \\t 分隔輸出「[數字]...」，最後換行輸出 GO!！")
        if not _has_node(c["tree"], (ast.For, ast.While)):
            return (False, "本題需要使用 for 或 while 迴圈倒數喔！")
        for n in (3, 1, 5):
            ok, out, _ = _run_sandbox(c["tree"], f"{n}\n")
            lines = [ln.rstrip("\r") for ln in out.splitlines() if ln.strip() != ""]
            exp_first = "\t".join(f"{k}..." for k in range(n, 0, -1))
            if not ok or len(lines) != 2 or lines[0].rstrip("\t ") != exp_first or lines[1].strip() != "GO!":
                return (False, "倒數輸出格式不符：第一行需以 \\t 分隔各個 [數字]...，第二行為 GO!！")
        return (True, "倒數數字 \\t 間隔與 GO! 結尾設計完全正確！")

    def _chk_714_chal(g):
        # 注意：小房子圖案本身含連續底線 "____"，會被共用 _parsed_cells 誤視為未填佔位符 "___" 而濾除，
        # 因此此題直接從 env["_ih"] 逐格解析並排除含 ___ 佔位符識別字/獨立空白之未填格。
        raw_ih = env.get("_ih") or env.get("In") or []
        grader_markers = (
            "__STUDENT_ENV__", "GRADER_SOURCE", "LOG_WEBHOOK_URL",
            "auto_grade_unit_", "authenticate_user", "學習成效自動評分報告",
        )
        c = None
        if isinstance(raw_ih, list):
            for item in reversed(raw_ih):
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
                unp = ast.unparse(tree)
                cm = _comment_lines(item)
                if "屋頂小房子圖案產生器" in cm:
                    c = {"tree": tree, "src": item, "unparsed": unp}
                    break
                if (("/____\\" in unp and "|____|" in unp)
                        or ('| "" |' in unp and ("/\\" in unp or "/\\\\" in unp))) and not any(
                        t != "屋頂小房子圖案產生器" and t in cm for t in ALL_TAGS):
                    c = {"tree": tree, "src": item, "unparsed": unp}
                    break
        if c is None:
            return (False, "請使用 print() 輸出包含屋頂與窗戶的 5 行 ASCII 小房子藝術圖形！")
        ok, out, _ = _run_sandbox(c["tree"])
        if not ok:
            return (False, "執行時發生錯誤，請檢查斜線、反斜線與雙引號的跳脫！")
        raw_lines = [ln.rstrip("\r") for ln in out.splitlines() if ln.strip() != ""]
        dedented = textwrap.dedent("\n".join(raw_lines)).splitlines()
        lines = [ln.rstrip() for ln in dedented]
        exp = ["  /\\", " /  \\", "/____\\", '| "" |', "|____|"]
        if lines != exp:
            return (False, "小房子圖案與題目範例不一致，請檢查空白縮排、反斜線 \\\\ 與雙引號 \\\"！")
        return (True, "ASCII 小房子幾何圖案繪製完全正確！")

    def _chk_715_chal(g):
        c = _find_by_tag_or_fallback(
            "懸賞通緝令排版器",
            lambda c: "WANTED" in c["unparsed"].upper() and _has_node(c["tree"], ast.Call),
        )
        if c is None:
            return (False, "請以多行字串設計包含 WANTED 標題、代號、賞金與引號台詞的通緝海報！")
        for name, bounty in (("ShadowFox", "50000"), ("IronWolf", "9999")):
            ok, out, _ = _run_sandbox(c["tree"], f"{name}\n{bounty}\n")
            nonempty = [ln for ln in out.splitlines() if ln.strip()]
            if (not ok or "WANTED" not in out.upper() or name not in out or bounty not in out
                    or ('"' not in out and "'" not in out) or len(nonempty) < 3):
                return (False, "懸賞海報需至少 3 行，且動態包含 WANTED、代號、賞金與至少一處引號台詞！")
        return (True, "WANTED 懸賞通緝令多行海報設計完整正確！")

    test_cases = [
        # ----------------------------------------------------------------------
        # 7-1-1 單引號與雙引號宣告 (20 分：範例5 / 填空5 / 練習5 / 挑戰5)
        # ----------------------------------------------------------------------
        ("7-1-1", "範例題", "單雙引號建立與型態檢測 (demo_hr071, demo_guild)", 5, ("demo_hr071", "demo_guild"),
         lambda g: _demo_check(
             {"demo_hr071", "demo_guild"},
             lambda ns: ns.get("demo_hr071") == "Shadow" and ns.get("demo_guild") == "Dragon Slayer",
             "已成功執行 7-1-1 範例程式！",
             "請點擊 7-1-1 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-1-1", "填空題", "成對引號字串宣告 (ptn_nm, spll_incn)", 5, ("ptn_nm", "spll_incn"),
         lambda g: _fill_check(
             lambda c: {"ptn_nm", "spll_incn"} <= c["top_names"],
             lambda ns: ns.get("ptn_nm") == "Healing Potion" and ns.get("spll_incn") == "Abracadabra",
             "成對引號宣告完全正確：ptn_nm 與 spll_incn 正確賦值！",
             "請在 7-1-1 填空題空格填入成對的單引號或雙引號並點擊播放鍵 ▶ 執行！"
         )),

        ("7-1-1", "練習題", "冒險者公會身份卡格式輸出 (Adventurer, Rank)", 5, (), _chk_711_prac),

        ("7-1-1", "挑戰題", "城市密碼驗證器 (Avalon / MagicPass)", 5, (), _chk_711_chal),

        # ----------------------------------------------------------------------
        # 7-1-2 引號互套免跳脫（外單內雙、外雙內單） (20 分)
        # ----------------------------------------------------------------------
        ("7-1-2", "範例題", "外雙內單與外單內雙範例 (demo_stt71, demo_dlg)", 5, ("demo_stt71", "demo_dlg"),
         lambda g: _demo_check(
             {"demo_stt71", "demo_dlg"},
             lambda ns: (ns.get("demo_stt71") == "It's a wonderful day for coding!"
                         and ns.get("demo_dlg") == 'Teacher said: "Practice makes perfect."'),
             "已成功執行 7-1-2 範例程式！",
             "請點擊 7-1-2 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-1-2", "填空題", "引號互套無衝突賦值 (sentence1, sentence2)", 5, ("sentence1", "sentence2"),
         lambda g: _fill_check(
             lambda c: {"sentence1", "sentence2"} <= c["top_names"],
             lambda ns: (ns.get("sentence1") == "It's time to level up!"
                         and ns.get("sentence2") == 'He shouted: "Victory!"'),
             "外單內雙與外雙內單引號互套成功！",
             "請在 7-1-2 填空題外部填入合適的外雙內單或外單內雙引號！"
         )),

        ("7-1-2", "練習題", "歷史名人名言錄引述雙引號排版", 5, (), _chk_712_prac),

        ("7-1-2", "挑戰題", "英文日記造句機 (Today's, I'm 單引號處理)", 5, (), _chk_712_chal),

        # ----------------------------------------------------------------------
        # 7-1-3 常用跳脫字元：換行 \n 與跳格 \t (20 分)
        # ----------------------------------------------------------------------
        ("7-1-3", "範例題", "換行 \\n 與跳格 \\t 排版 (demo_poem, demo_table)", 5, ("demo_poem", "demo_table"),
         lambda g: _demo_check(
             {"demo_poem", "demo_table"},
             lambda ns: ("春眠不覺曉" in str(ns.get("demo_poem", ""))
                         and "Knight\t120\t30" in str(ns.get("demo_table", ""))),
             "已成功執行 7-1-3 範例程式！",
             "請點擊 7-1-3 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-1-3", "填空題", "跳脫字元表格卡片排版 (card 包含 \\t 與 \\n)", 5, ("card",),
         lambda g: _fill_check(
             lambda c: "card" in c["top_names"],
             lambda ns: ns.get("card") == "Name\tAlice\nScore\t95",
             "正確運用 \\t 水平跳格與 \\n 換行排版！",
             "請在 7-1-3 填空題空格處正確填入 \\t 與 \\n！"
         )),

        ("7-1-3", "練習題", "自動收據生成器兩行跳格排版 (Item, Price)", 5, (), _chk_713_prac),

        ("7-1-3", "挑戰題", "倒數計時多行告示牌 (跳格 \\t 與換行 GO!)", 5, (), _chk_713_chal),

        # ----------------------------------------------------------------------
        # 7-1-4 特殊跳脫：反斜線 \\ 與同類引號 \" (20 分)
        # ----------------------------------------------------------------------
        ("7-1-4", "範例題", "路徑與跳脫防護範例 (demo_path, demo_m071, demo_shrug)", 5, ("demo_path", "demo_m071", "demo_shrug"),
         lambda g: _demo_check(
             {"demo_path", "demo_m071", "demo_shrug"},
             lambda ns: (ns.get("demo_path") == "C:\\Program Files\\Python313\\python.exe"
                         and ns.get("demo_m071") == "It's a secret that shouldn't be told."
                         and ns.get("demo_shrug") == "¯\\_(ツ)_/¯"),
             "已成功執行 7-1-4 範例程式！",
             "請點擊 7-1-4 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-1-4", "填空題", "雙引號與反斜線跳脫字元 (quote_text)", 5, ("quote_text",),
         lambda g: _fill_check(
             lambda c: "quote_text" in c["top_names"],
             lambda ns: ns.get("quote_text") == 'He said: "It\'s cool!" \\(^_^)/',
             "雙引號 \\\" 與反斜線 \\\\ 跳脫完全符合要求！",
             "請在 7-1-4 填空題空格填入 \\\" 與 \\\\ 完成跳脫！"
         )),

        ("7-1-4", "練習題", "系統完整檔案路徑反斜線拼裝", 5, (), _chk_714_prac),

        ("7-1-4", "挑戰題", "屋頂小房子 ASCII 圖案輸出", 5, (), _chk_714_chal),

        # ----------------------------------------------------------------------
        # 7-1-5 三引號多行字串：保留完整排版 (20 分)
        # ----------------------------------------------------------------------
        ("7-1-5", "範例題", "三引號多行選單範例 (demo_bnnr)", 5, ("demo_bnnr",),
         lambda g: _demo_check(
             {"demo_bnnr"},
             lambda ns: ("WELCOME TO PYTHON DUNGEON!" in str(ns.get("demo_bnnr", ""))
                         and "3. Exit Game" in str(ns.get("demo_bnnr", ""))),
             "已成功執行 7-1-5 範例程式！",
             "請點擊 7-1-5 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-1-5", "填空題", "三引號多行公告文字 (annn)", 5, ("annn",),
         lambda g: _fill_check(
             lambda c: "annn" in c["top_names"],
             lambda ns: (isinstance(ns.get("annn"), str)
                         and "【公會公告】" in ns.get("annn")
                         and "維護時間" in ns.get("annn")
                         and "\n" in ns.get("annn")),
             "三引號多行公告宣告成功！",
             "請在 7-1-5 填空題前後空格填入連續 3 個引號（\"\"\" 或 '''）！",
             src_pred=lambda c: _has_triple_quote(c["src"]),
         )),

        ("7-1-5", "練習題", "冒險餐館當日菜單三引號排版 (TODAY'S MENU)", 5, (), _chk_715_prac),

        ("7-1-5", "挑戰題", "懸賞通緝令多行海報排版 (WANTED 海報)", 5, (), _chk_715_chal),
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
        badge = '🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通字串表示法、引號互套、跳脫字元與三引號排版，文字塑形功力超群！'
    elif total_score >= 80:
        badge = '🥈 卓越冒險者（銀牌徽章 🥈）—— 表現優異，跳脫字元與多行排版思維清晰敏銳！'
    elif total_score >= 60:
        badge = '🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目微調引號與跳脫細節！'
    else:
        badge = '🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 7-1：字串表示法與跳脫字元 —— 自動評分報告")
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
        "unit": "7-1",
        "unit_title": "字串表示法與跳脫字元",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_7_1.py",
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
auto_grade_unit_7_1()

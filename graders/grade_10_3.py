# ==============================================================================
# 🧪 《PythAPCS123》單元 10-3：字典概念、建立與鍵值對存取（Key-Value） —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_10_3.py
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
NOTEBOOK_FILE = "PythAPCS123_10-3_dictionary_concept_creation_and_access.ipynb"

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


def auto_grade_unit_10_3(env=None):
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
        final_google_name = "未認證"
        combined_display_name = f"{declared_name} (未認證)"

    # 4. 取得台灣時間（UTC+8）
    tz_tw = timezone(timedelta(hours=8))
    timestamp_str = datetime.now(tz_tw).strftime("%Y-%m-%d %H:%M:%S")

    # --------------------------------------------------------------------------
    # 單元 10-3 專用工具：逐格 AST 定位＋隔離 stdin/stdout 沙盒對拍
    # --------------------------------------------------------------------------
    import io
    import re
    import contextlib

    cells = _parsed_cells(env)

    def _first_line(cell):
        lines = cell["src"].strip().splitlines()
        return lines[0] if lines else ""

    def _match_tag(cell, keyword):
        return keyword in _first_line(cell)

    def _is_tagged(cell):
        head = _first_line(cell)
        return any(k in head for k in ("範例 10.3.", "填空 10.3.", "練習 10.3.", "挑戰 10.3."))

    def _find_cell(tag, fallback_pred):
        found = _latest_cell(cells, lambda c: _match_tag(c, tag))
        if found is not None:
            return found
        return _latest_cell(cells, lambda c: not _is_tagged(c) and fallback_pred(c))

    def _has_io(cell):
        for node in ast.walk(cell["tree"]):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "input":
                return True
        return False

    def _has_call(cell, func_name):
        for node in ast.walk(cell["tree"]):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id == func_name:
                    return True
                if isinstance(node.func, ast.Attribute) and node.func.attr == func_name:
                    return True
        return False

    def _has_dict_usage(cell):
        if _has_call(cell, "dict"):
            return True
        return any(isinstance(node, ast.Dict) for node in ast.walk(cell["tree"]))

    def _run_io_cell(cell, stdin_text):
        lines_in = stdin_text.splitlines()
        idx_box = [0]

        def _fake_input(_prompt=""):
            if idx_box[0] >= 200:
                raise EOFError("input limit")
            if idx_box[0] >= len(lines_in):
                raise EOFError("EOF")
            line_out = lines_in[idx_box[0]]
            idx_box[0] += 1
            return line_out

        buf = io.StringIO()
        old_stdin = sys.stdin
        ns = {"input": _fake_input}
        try:
            sys.stdin = io.StringIO(stdin_text)
            with contextlib.redirect_stdout(buf):
                exec(compile(cell["tree"], "<student>", "exec"), ns, ns)
        except StopIteration:
            return None, "輸入次數超過預期"
        except Exception as exc:
            return None, f"{type(exc).__name__}: {exc}"
        finally:
            sys.stdin = old_stdin
        return buf.getvalue().replace("\r\n", "\n"), None

    def _non_empty_lines(text):
        return [ln.strip() for ln in text.splitlines() if ln.strip()]

    def _extract_ints(text):
        return [int(tok) for tok in re.findall(r"-?\d+", text)]

    def _run_cases(cell, cases, checker_fn, empty_msg):
        if cell is None:
            return False, empty_msg
        if not _has_io(cell):
            return False, "本題需使用 input() 讀取測試資料，不可硬寫固定答案！"
        for stdin_text, expected in cases:
            out, err = _run_io_cell(cell, stdin_text)
            if err is not None:
                return False, f"測資執行失敗（{err}）。"
            ok_case, fail_msg = checker_fn(out, expected)
            if not ok_case:
                return False, fail_msg
        return True, "多組測資對拍全數通過！"

    # --------------------------------------------------------------------------
    # 範例題（6 題共 25 分）
    # --------------------------------------------------------------------------
    def _chk_ex1(g):
        if g.get("demo_scdct") == {"Alice": 95, "Bob": 88, "Charlie": 92} and g.get("demo_csc") == 92:
            return True, "已執行範例 10.3.1（串列 vs 字典查詢對比）！"
        return False, "請執行上方『範例 10.3.1』儲存格。"

    def _chk_ex2(g):
        if (
            g.get("demo_dempt") == {}
            and g.get("demo_fprcs") == {"apple": 30, "banana": 15, "cherry": 50}
            and g.get("demo_ddm") == {"A": 99, "B": 20}
        ):
            return True, "已執行範例 10.3.2（空字典與重複鍵覆蓋）！"
        return False, "請執行上方『範例 10.3.2』儲存格。"

    def _chk_ex3(g):
        if g.get("demo_uags") == {"David": 18, 101: 20} and g.get("demo_gdmap") == {(0, 0): "起點", (1, 2): "寶箱", (3, 4): "終點"}:
            return True, "已執行範例 10.3.3（合法 Key 與元組鍵）！"
        return False, "請執行上方『範例 10.3.3』儲存格。"

    def _chk_ex4(g):
        if g.get("demo_invn") == {"sword": 1, "shield": 2, "potion": 5} and g.get("demo_qitm") == "bow":
            return True, "已執行範例 10.3.4（if in 安全防禦 KeyError）！"
        return False, "請執行上方『範例 10.3.4』儲存格。"

    def _chk_ex5(g):
        if g.get("demo_stock") == {"apple": 15, "banana": 20, "orange": 30} and g.get("demo_vcnts") == {"Alice": 3, "Bob": 2, "Charlie": 1}:
            return True, "已執行範例 10.3.5（動態增修與投票計數）！"
        return False, "請執行上方『範例 10.3.5』儲存格。"

    def _chk_ex6(g):
        if g.get("demo_sc15") == {"Alice": 95} and g.get("demo_cval") == 92 and g.get("demo_dval") == "不存在無須刪除":
            return True, "已執行範例 10.3.6（del 與 pop 安全刪除）！"
        return False, "請執行上方『範例 10.3.6』儲存格。"

    # --------------------------------------------------------------------------
    # 填空題（6 題共 25 分）
    # --------------------------------------------------------------------------
    def _chk_fill1(g):
        if g.get("tg_nm") != "東京羽田機場":
            return False, "請將 ___ 填入 \"HND\"，取出東京羽田機場。"
        cell = _latest_cell(cells, lambda c: _match_tag(c, "填空 10.3.1"))
        if cell is not None and "airports" not in cell["unparsed"]:
            return False, "請從 airports 字典存取 \"HND\"。"
        return True, "成功讀取 airports['HND']！"

    def _chk_fill2(g):
        if g.get("itm_prcs") != {"book": 250, "pen": 30}:
            return False, "請將書本價格設為 250、原子筆價格設為 30。"
        return True, "商品價格字典宣告正確！"

    def _chk_fill3(g):
        if g.get("brd103") != {(1, 3): "QUEEN", (2, 2): "KNIGHT"}:
            return False, "請以 ps1/ps2 或 (1, 3)/(2, 2) 作為鍵存入棋盤字典 brd103。"
        return True, "座標元組鍵棋盤建立正確！"

    def _chk_fill4(g):
        if g.get("tg_cntr") != "Canada":
            return False, "請保留 tg_cntr = 'Canada' 並完成 if tg_cntr in capitals: 判斷。"
        cell = _find_cell(
            "填空 10.3.4",
            lambda c: "capitals" in c["unparsed"] and "tg_cntr" in c["unparsed"],
        )
        if cell is None:
            return False, "請完成並執行『填空 10.3.4』儲存格（將 ___ 替換為 tg_cntr）。"
        has_in_check = any(
            isinstance(n, ast.Compare)
            and any(isinstance(op, ast.In) for op in n.ops)
            and isinstance(n.left, ast.Name)
            and n.left.id == "tg_cntr"
            for n in ast.walk(cell["tree"])
        )
        if not has_in_check:
            return False, "請在條件式中使用 tg_cntr in capitals 安全檢查！"
        return True, "成功使用 in 運算子防禦 KeyError！"

    def _chk_fill5(g):
        if g.get("counts") != {"A": 3, "B": 1}:
            return False, "請在兩個 ___ 皆填入 1，使 counts == {'A': 3, 'B': 1}。"
        return True, "計數初值與累加邏輯完全正確！"

    def _chk_fill6(g):
        if g.get("stts103") != "NOT_FOUND" or g.get("users") != {"user1": "ACTIVE", "user2": "ACTIVE"}:
            return False, "請將 ___ 填入 'NOT_FOUND' 作為 pop() 預設回傳值。"
        cell = _latest_cell(cells, lambda c: _match_tag(c, "填空 10.3.6"))
        if cell is not None and not _has_call(cell, "pop"):
            return False, "請使用 users.pop('user3', 'NOT_FOUND')。"
        return True, "成功使用 pop() 預設值安全防禦！"

    # --------------------------------------------------------------------------
    # 練習題（6 題共 25 分，全部 input() 沙盒多組對拍）
    # --------------------------------------------------------------------------
    def _chk_prac1(g):
        cell = _find_cell("練習 10.3.1", lambda c: _has_io(c) and _has_dict_usage(c) and ("NOT_FOUND" not in c["unparsed"]) and ("phone_book" in c["unparsed"]))
        if cell is None:
            return False, "請完成並執行『練習 10.3.1：電話簿快速查號台』。"
        if not _has_dict_usage(cell):
            return False, "請使用字典儲存聯絡人資料。"
        cases = [
            ("Alice 0912345678\nBob 0987654321\nAlice\n", "0912345678"),
            ("David 02-23456789\nEmily 04-87654321\nEmily\n", "04-87654321"),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines or lines[-1] != exp:
                return False, f"查詢電話不符，預期：{exp}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『練習 10.3.1』。")

    def _chk_prac2(g):
        cell = _find_cell(
            "練習 10.3.2",
            lambda c: _has_io(c)
            and _has_dict_usage(c)
            and _has_call(c, "len")
            and ("for " not in c["unparsed"])
            and ("if " in c["unparsed"]),
        )
        if cell is None:
            return False, "請完成並執行『練習 10.3.2：學生學號登錄卡建置』。"
        cases = [
            ("102 Bob\n101 Alice\n", (2, "Alice")),
            ("205 Ken\n208 May\n", (2, "Ken")),
            ("9 Zeta\n10 Alpha\n", (2, "Zeta")),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if len(lines) < 2:
                return False, "請輸出兩行：字典長度 與 學號較小者姓名。"
            if _extract_ints(lines[0]) != [exp[0]] or lines[1] != exp[1]:
                return False, f"輸出不符，預期：{exp[0]} / {exp[1]}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『練習 10.3.2』。")

    def _chk_prac3(g):
        cell = _find_cell("練習 10.3.3", lambda c: _has_io(c) and _has_dict_usage(c) and ("trsr_map" in c["unparsed"]))
        if cell is None:
            return False, "請完成並執行『練習 10.3.3：網格寶物定位查詢機』。"
        if not _has_dict_usage(cell):
            return False, "請以元組 (r, c) 為鍵建立字典。"
        cases = [
            ("0 1 GOLD\n2 3 GEM\n0 1\n", "GOLD"),
            ("1 1 SWORD\n3 4 SHIELD\n3 4\n", "SHIELD"),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines or lines[-1] != exp:
                return False, f"寶物代號不符，預期：{exp}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『練習 10.3.3』。")

    def _chk_prac4(g):
        cell = _find_cell("練習 10.3.4", lambda c: _has_io(c) and _has_dict_usage(c) and ("NOT FOUND" in c["unparsed"]))
        if cell is None:
            return False, "請完成並執行『練習 10.3.4：安全圖書館借閱查詢機』。"
        cases = [
            ("2\nPython Alice\nAlgorithm Bob\nPython\n", "Alice"),
            ("2\nMath Charlie\nScience David\nEnglish\n", "NOT FOUND"),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines or lines[-1] != exp:
                return False, f"查詢結果不符，預期：{exp}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『練習 10.3.4』。")

    def _chk_prac5(g):
        cell = _find_cell("練習 10.3.5", lambda c: _has_io(c) and _has_dict_usage(c) and ("+=" in c["unparsed"] or ".get(" in c["unparsed"]) and ("max(" not in c["unparsed"]))
        if cell is None:
            return False, "請完成並執行『練習 10.3.5：動態商品庫存管理員』。"
        cases = [
            ("3\nPen 10\nPen -3\nBook 5\nPen\n", [7]),
            ("2\nApple 50\nBanana 20\nOrange\n", [0]),
            ("4\nItem 1\nItem 2\nItem -5\nItem 10\nItem\n", [8]),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != exp:
                return False, f"最終庫存不符，預期：{exp[0]}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『練習 10.3.5』。")

    def _chk_prac6(g):
        cell = _find_cell("練習 10.3.6", lambda c: _has_io(c) and _has_call(c, "pop") and ("-1" in c["unparsed"]))
        if cell is None:
            return False, "請完成並執行『練習 10.3.6：會員登出與註銷系統』。"
        if not _has_call(cell, "pop"):
            return False, "請使用 pop(remove_id, -1) 註銷會員。"
        cases = [
            ("3\nuserA 100\nuserB 250\nuserC 50\nuserB\n", ([250], [2])),
            ("2\nvip1 999\nvip2 888\nguest\n", ([-1], [2])),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if len(lines) < 2:
                return False, "請輸出兩行：結算點數（或 -1）與剩餘人數。"
            if _extract_ints(lines[0]) != exp[0] or _extract_ints(lines[1]) != exp[1]:
                return False, f"輸出不符，預期：{exp[0][0]} / {exp[1][0]}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『練習 10.3.6』。")

    # --------------------------------------------------------------------------
    # 挑戰題（6 題共 25 分，全部 input() 沙盒多組對拍）
    # --------------------------------------------------------------------------
    def _chk_chal1(g):
        cell = _find_cell("挑戰 10.3.1", lambda c: _has_io(c) and _has_dict_usage(c) and ("NOT_FOUND" in c["unparsed"]))
        if cell is None:
            return False, "請完成並執行『挑戰 10.3.1：單字英翻中對照小辭典』。"
        cases = [
            ("3\napple 蘋果\nbanana 香蕉\ncat 貓\nbanana\n", "香蕉"),
            ("2\ndog 狗\nfish 魚\nbird\n", "NOT_FOUND"),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines or lines[-1] != exp:
                return False, f"查詢結果不符，預期：{exp}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『挑戰 10.3.1』。")

    def _chk_chal2(g):
        cell = _find_cell("挑戰 10.3.2", lambda c: _has_io(c) and _has_dict_usage(c) and _has_call(c, "len") and ("for " not in c["unparsed"]))
        if cell is None:
            return False, "請完成並執行『挑戰 10.3.2：重複鍵覆蓋歷史追蹤器』。"
        cases_4l = [
            ("7\n10\n20\n30\n", (1, 30)),
            ("100\n5\n-2\n99\n", (1, 99)),
        ]
        cases_2l = [
            ("7\n10 20 30\n", (1, 30)),
            ("100\n5 -2 99\n", (1, 99)),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if len(lines) < 2:
                return False, "請輸出兩行：最終字典長度（1）與最終留存數值。"
            if _extract_ints(lines[0]) != [exp[0]] or _extract_ints(lines[1]) != [exp[1]]:
                return False, f"輸出不符，預期：{exp[0]} / {exp[1]}。"
            return True, ""

        if not _has_io(cell):
            return False, "本題需使用 input() 讀取測試資料。"
        ok_4l, msg_4l = _run_cases(cell, cases_4l, _cmp, "")
        if ok_4l:
            return True, "重複鍵覆蓋測試全數通過！"
        ok_2l, _ = _run_cases(cell, cases_2l, _cmp, "")
        if ok_2l:
            return True, "重複鍵覆蓋測試全數通過！"
        return False, msg_4l

    def _chk_chal3(g):
        cell = _find_cell(
            "挑戰 10.3.3",
            lambda c: _has_io(c)
            and _has_dict_usage(c)
            and ("+=" in c["unparsed"] or ".get(" in c["unparsed"])
            and ("max(" not in c["unparsed"])
            and ("map(" in c["unparsed"]),
        )
        if cell is None:
            return False, "請完成並執行『挑戰 10.3.3：座標點重疊價值累加器』。"
        cases = [
            ("4\n1 2 10\n3 4 5\n1 2 20\n1 2 -3\n1 2\n", [27]),
            ("2\n0 0 7\n1 1 8\n2 2\n", [0]),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != exp:
                return False, f"座標總價值不符，預期：{exp[0]}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『挑戰 10.3.3』。")

    def _chk_chal4(g):
        cell = _find_cell("挑戰 10.3.4", lambda c: _has_io(c) and ("NONE" in c["unparsed"]) and ("code_map" in c["unparsed"]))
        if cell is None:
            return False, "請完成並執行『挑戰 10.3.4：多鍵連續查詢與未命中計數』。"
        cases = [
            ("4\nA\nZ\nB\nX\n", ["ALPHA", "NONE", "BRAVO", "NONE", "2"]),
            ("2\nC\nA\n", ["CHARLIE", "ALPHA", "0"]),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if lines != exp:
                return False, f"查詢輸出不符，預期：{' / '.join(exp)}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『挑戰 10.3.4』。")

    def _chk_chal5(g):
        cell = _find_cell("挑戰 10.3.5", lambda c: _has_io(c) and _has_dict_usage(c) and _has_call(c, "max"))
        if cell is None:
            return False, "請完成並執行『挑戰 10.3.5：字串單字出現次數統計與最高票』。"
        cases = [
            ("cat dog cat bird cat dog\n", (3, 3)),
            ("a b c d\n", (4, 1)),
            ("go go go\n", (1, 3)),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if len(lines) < 2:
                return False, "請輸出兩行：不同單字總數 與 最高出現次數。"
            if _extract_ints(lines[0]) != [exp[0]] or _extract_ints(lines[1]) != [exp[1]]:
                return False, f"輸出不符，預期：{exp[0]} / {exp[1]}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『挑戰 10.3.5』。")

    def _chk_chal6(g):
        cell = _find_cell("挑戰 10.3.6", lambda c: _has_io(c) and _has_call(c, "pop") and ("players" in c["unparsed"]))
        if cell is None:
            return False, "請完成並執行『挑戰 10.3.6：黑名單過濾清理器』。"
        cases = [
            ("3\nBob\nGhost\nBob\n", [3]),
            ("4\nAlice\nBob\nCharlie\nDavid\n", [0]),
            ("2\nNoOne\nAnother\n", [4]),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != exp:
                return False, f"剩餘合格人數不符，預期：{exp[0]}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『挑戰 10.3.6』。")

    test_cases = [
        ("10-3-1", "範例題", "串列查詢與字典直達對比", 5, ["demo_scdct", "demo_csc"], _chk_ex1),
        ("10-3-1", "填空題", "體驗字典鍵值映射讀取", 5, ["tg_nm"], _chk_fill1),
        ("10-3-1", "練習題", "電話簿快速查號台", 5, [], _chk_prac1),
        ("10-3-1", "挑戰題", "單字英翻中對照小辭典", 5, [], _chk_chal1),

        ("10-3-2", "範例題", "字典建立與重複鍵覆蓋", 4, ["demo_dempt", "demo_fprcs", "demo_ddm"], _chk_ex2),
        ("10-3-2", "填空題", "宣告商品價格字典", 4, ["itm_prcs"], _chk_fill2),
        ("10-3-2", "練習題", "學生學號登錄卡建置", 4, [], _chk_prac2),
        ("10-3-2", "挑戰題", "重複鍵覆蓋歷史追蹤器", 4, [], _chk_chal2),

        ("10-3-3", "範例題", "合法 Key 與元組鍵示範", 4, ["demo_uags", "demo_gdmap"], _chk_ex3),
        ("10-3-3", "填空題", "使用二維座標元組作鍵", 4, ["brd103"], _chk_fill3),
        ("10-3-3", "練習題", "網格寶物定位查詢機", 4, [], _chk_prac3),
        ("10-3-3", "挑戰題", "座標點重疊價值累加器", 4, [], _chk_chal3),

        ("10-3-4", "範例題", "KeyError 與 if in 安全防禦", 4, ["demo_invn", "demo_qitm"], _chk_ex4),
        ("10-3-4", "填空題", "使用 in 防禦 KeyError", 4, ["tg_cntr"], _chk_fill4),
        ("10-3-4", "練習題", "安全圖書館借閱查詢機", 4, [], _chk_prac4),
        ("10-3-4", "挑戰題", "多鍵連續查詢與未命中計數", 4, [], _chk_chal4),

        ("10-3-5", "範例題", "動態增修與安全頻率累加", 4, ["demo_stock", "demo_vcnts"], _chk_ex5),
        ("10-3-5", "填空題", "補齊開票初值與累加邏輯", 4, ["counts"], _chk_fill5),
        ("10-3-5", "練習題", "動態商品庫存管理員", 4, [], _chk_prac5),
        ("10-3-5", "挑戰題", "單字出現次數統計與最高票", 4, [], _chk_chal5),

        ("10-3-6", "範例題", "del 與 pop() 安全彈出對比", 4, ["demo_sc15", "demo_cval", "demo_dval"], _chk_ex6),
        ("10-3-6", "填空題", "使用帶預設值 pop 安全移除", 4, ["stts103", "users"], _chk_fill6),
        ("10-3-6", "練習題", "會員登出與註銷系統", 4, [], _chk_prac6),
        ("10-3-6", "挑戰題", "黑名單過濾清理器", 4, [], _chk_chal6),
    ]

    item_results = []
    pass_count = 0
    item_outputs = []

    for uid, qtype, name, pts, watch, checker in test_cases:
        try:
            ok, msg = checker(env)
        except Exception as exc:
            ok, msg = False, f"檢驗時發生異常：{exc}"

        item_score = pts if ok else 0
        if ok:
            total_score += pts
            pass_count += 1
            icon = "✅"
            status = f"通過 (+{pts}分)"
        else:
            icon = "❌"
            status = "未通過 (0分)"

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
        badge = '🏆 完美滿分！你已經徹底攻克字典核心技術，具備 APCS 實戰高手水準！'
    elif total_score >= 80:
        badge = '🌟 優秀！觀念掌握非常扎實，稍微細心檢查即可登峰造極！'
    elif total_score >= 60:
        badge = '👍 及格！基本概念已建立，建議複習未通過的題目加強熟悉度！'
    else:
        badge = '💪 請再接再厲！建議回到上方微型階梯逐題操作並執行程式碼！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 10-3：字典概念、建立與鍵值對存取（Key-Value） —— 自動評分報告")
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
        "unit": "10-3",
        "unit_title": "字典概念、建立與鍵值對存取（Key-Value）",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_10_3.py",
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
auto_grade_unit_10_3()

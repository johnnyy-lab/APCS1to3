# ==============================================================================
# 🧪 《PythAPCS123》單元 9-6：矩陣幾何操作與逆推還原（APCS b266 專題） —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_9_6.py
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
NOTEBOOK_FILE = "PythAPCS123_9-6_matrix_geometric_transformations_and_apcs_b266.ipynb"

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


def auto_grade_unit_9_6(env=None):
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

    def _run_cell_sandbox(cell, extra_inputs=None):
        import io
        if cell is None:
            return None
        lines = []
        inp_iter = iter(extra_inputs or [])
        inp_calls = [0]

        def _fake_print(*args, sep=" ", end="\n", **_kwargs):
            lines.append(sep.join(str(a) for a in args) + end)

        def _fake_input(_prompt=""):
            inp_calls[0] += 1
            if inp_calls[0] > 200:
                raise EOFError("EOF")
            try:
                return next(inp_iter)
            except StopIteration:
                raise EOFError("EOF")

        sandbox = {"__name__": "__grader_sandbox__", "print": _fake_print}
        old_stdin = sys.stdin
        if extra_inputs is not None:
            sandbox["input"] = _fake_input
            sys.stdin = io.StringIO("\n".join(extra_inputs) + "\n")
        try:
            exec(compile(cell["tree"], "<cell>", "exec"), sandbox)
        except BaseException:
            return None
        finally:
            if extra_inputs is not None:
                sys.stdin = old_stdin
        stdout = "".join(lines)
        sandbox["_stdout"] = stdout
        sandbox["_lines"] = [ln.strip() for ln in stdout.splitlines() if ln.strip()]
        return sandbox

    def _has_call(tree, name):
        return any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == name
            for node in ast.walk(tree)
        )

    def _has_io(tree):
        has_in = _has_call(tree, "input") or "stdin" in ast.unparse(tree)
        return has_in and _has_call(tree, "print")

    def _is_tagged(src):
        return any(f"9.6.{i}" in src for i in range(1, 7))

    def _has_sub_assign(tree):
        return any(
            isinstance(node, ast.Assign)
            and any(isinstance(sub, ast.Subscript) for t in node.targets for sub in ast.walk(t))
            for node in ast.walk(tree)
        )

    def _eval_io_cases(cell, cases, extra_ast_ok=None):
        if cell is None:
            return False
        if extra_ast_ok is not None and not extra_ast_ok(cell):
            return False
        for inp_lines, expect_lines in cases:
            sb = _run_cell_sandbox(cell, extra_inputs=inp_lines)
            if sb is None:
                return False
            got = sb["_lines"]
            if len(got) != len(expect_lines):
                return False
            for g_ln, e_ln in zip(got, expect_lines):
                if g_ln.split() != e_ln.split():
                    return False
        return True

    def _check_io_problem(tag_keywords, cases, ok_msg, fail_msg, extra_ast_ok=None):
        tagged_cell = _latest_cell(
            cells,
            lambda c: all(k in c["src"] for k in tag_keywords) and _has_io(c["tree"]),
        )
        if tagged_cell is not None:
            if _eval_io_cases(tagged_cell, cases, extra_ast_ok=extra_ast_ok):
                return True, ok_msg
            return False, fail_msg
        # 無題號註解備援：由新到舊找未被其他題號標記且通過全部測資的 I/O 格
        for c in reversed(cells):
            if c["is_demo"] or not _has_io(c["tree"]) or _is_tagged(c["src"]):
                continue
            if _eval_io_cases(c, cases, extra_ast_ok=extra_ast_ok):
                return True, ok_msg
        return False, fail_msg

    # 9-6-1
    def _check_961_demo(g):
        if g.get("demo_flpph") == [[3, 2, 1], [6, 5, 4]]:
            return True, "已執行 9-6-1 範例：2x3 矩陣水平翻轉！"
        if _latest_cell(cells, lambda c: "demo_flpph" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-6-1 範例：2x3 矩陣水平翻轉！"
        return False, "請先點擊 9-6-1 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_961_fill(g):
        expected = [[40, 30, 20, 10], [80, 70, 60, 50]]
        cell = _latest_cell(cells, lambda c: "gd096" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("gd096") == expected:
                return True, "原地交換水平翻轉 gd096 填空正確！"
            return False, "請在 9-6-1 填空題補齊 C096 - 1 - c！"
        if not cells and g.get("gd096") == expected:
            return True, "原地交換水平翻轉 gd096 填空正確！"
        return False, "請在 9-6-1 填空題完成填空並執行！"

    def _check_961_prac(_g):
        return _check_io_problem(
            ("9.6.1", "練習"),
            [
                (["2 3", "1 2 3", "4 5 6"], ["3 2 1", "6 5 4"]),
                (["3 2", "7 8", "9 1", "3 4"], ["8 7", "1 9", "4 3"]),
            ],
            "水平翻轉檢驗器對拍完全正確！",
            "請在 9-6-1 練習題讀取 R, C 與矩陣並輸出水平翻轉後結果！",
        )

    def _check_961_chal(_g):
        return _check_io_problem(
            ("9.6.1", "挑戰"),
            [
                (["2 3", "1 2 1", "5 9 5"], ["Horizontally Symmetric"]),
                (["2 3", "1 2 1", "5 9 6"], ["Not Symmetric"]),
            ],
            "水平鏡像對稱檢查員對拍完全正確！",
            "請在 9-6-1 挑戰題判斷是否水平鏡像對稱（輸出 Horizontally Symmetric 或 Not Symmetric）！",
        )

    # 9-6-2
    def _check_962_demo(g):
        if g.get("demo_flppv") == [[7, 8, 9], [4, 5, 6], [1, 2, 3]]:
            return True, "已執行 9-6-2 範例：3x3 矩陣垂直翻轉！"
        if _latest_cell(cells, lambda c: "demo_flppv" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-6-2 範例：3x3 矩陣垂直翻轉！"
        return False, "請先點擊 9-6-2 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_962_fill(g):
        expected = [[40, 41, 42], [30, 31, 32], [20, 21, 22], [10, 11, 12]]
        cell = _latest_cell(cells, lambda c: "brd096" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("brd096") == expected:
                return True, "列交換原地垂直翻轉 brd096 填空正確！"
            return False, "請在 9-6-2 填空題補齊 R17 - 1 - r！"
        if not cells and g.get("brd096") == expected:
            return True, "列交換原地垂直翻轉 brd096 填空正確！"
        return False, "請在 9-6-2 填空題完成填空並執行！"

    def _check_962_prac(_g):
        return _check_io_problem(
            ("9.6.2", "練習"),
            [
                (["2 3", "1 2 3", "4 5 6"], ["4 5 6", "1 2 3"]),
                (["3 3", "10 20 30", "40 50 60", "70 80 90"], ["70 80 90", "40 50 60", "10 20 30"]),
            ],
            "垂直翻轉操作員對拍完全正確！",
            "請在 9-6-2 練習題讀取 R, C 與矩陣並輸出垂直翻轉後結果！",
        )

    def _check_962_chal(_g):
        return _check_io_problem(
            ("9.6.2", "挑戰"),
            [
                (["3 2", "1 2", "9 8", "1 2"], ["Vertically Symmetric"]),
                (["3 2", "1 2", "9 8", "2 1"], ["Not Symmetric"]),
            ],
            "垂直對稱性檢測對拍完全正確！",
            "請在 9-6-2 挑戰題判斷是否垂直鏡像對稱（輸出 Vertically Symmetric 或 Not Symmetric）！",
        )

    # 9-6-3
    def _check_963_demo(g):
        if g.get("demo_trns") == [[1, 4], [2, 5], [3, 6]]:
            return True, "已執行 9-6-3 範例：2x3 矩陣轉置為 3x2！"
        if _latest_cell(cells, lambda c: "demo_trns" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-6-3 範例：2x3 矩陣轉置為 3x2！"
        return False, "請先點擊 9-6-3 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_963_fill(g):
        expected = [[1, 5, 9], [2, 6, 10], [3, 7, 11], [4, 8, 12]]
        cell = _latest_cell(cells, lambda c: "origin" in c["top_names"] and "new_mat" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("new_mat") == expected:
                return True, "矩陣轉置生成式 new_mat 填空正確！"
            return False, "請在 9-6-3 填空題補齊 R18、C10 與 new_mat[c][r]！"
        if not cells and g.get("new_mat") == expected:
            return True, "矩陣轉置生成式 new_mat 填空正確！"
        return False, "請在 9-6-3 填空題完成填空並執行！"

    def _check_963_prac(_g):
        return _check_io_problem(
            ("9.6.3", "練習"),
            [
                (["2 3", "1 2 3", "4 5 6"], ["1 4", "2 5", "3 6"]),
                (["1 4", "10 20 30 40"], ["10", "20", "30", "40"]),
            ],
            "矩陣轉置產生器對拍完全正確！",
            "請在 9-6-3 練習題讀取 R, C 與矩陣並輸出轉置後的 C x R 矩陣！",
        )

    def _check_963_chal(_g):
        return _check_io_problem(
            ("9.6.3", "挑戰"),
            [
                (["3", "1 2 3", "4 5 6", "7 8 9"], ["1 4 7", "2 5 8", "3 6 9"]),
                (["2", "10 20", "30 40"], ["10 30", "20 40"]),
            ],
            "方陣原地轉置對拍完全正確！",
            "請在 9-6-3 挑戰題對 NxN 方陣進行原地轉置交換並輸出！",
            extra_ast_ok=lambda c: _has_sub_assign(c["tree"]),
        )

    # 9-6-4
    def _check_964_demo(g):
        if g.get("demo_rcw") == [[4, 1], [5, 2], [6, 3]]:
            return True, "已執行 9-6-4 範例：2x3 矩陣順時針旋轉 90 度！"
        if _latest_cell(cells, lambda c: "demo_rcw" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-6-4 範例：2x3 矩陣順時針旋轉 90 度！"
        return False, "請先點擊 9-6-4 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_964_fill(g):
        expected = [[50, 30, 10], [60, 40, 20]]
        cell = _latest_cell(cells, lambda c: "A096" in c["top_names"] and "rotated" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("rotated") == expected:
                return True, "轉置加水平翻轉順時針旋轉 90 度填空正確！"
            return False, "請在 9-6-4 填空題補齊 row[::-1]！"
        if not cells and g.get("rotated") == expected:
            return True, "轉置加水平翻轉順時針旋轉 90 度填空正確！"
        return False, "請在 9-6-4 填空題完成填空並執行！"

    def _check_964_prac(_g):
        return _check_io_problem(
            ("9.6.4", "練習"),
            [
                (["2 3", "1 2 3", "4 5 6"], ["4 1", "5 2", "6 3"]),
                (["3 3", "1 2 3", "4 5 6", "7 8 9"], ["7 4 1", "8 5 2", "9 6 3"]),
            ],
            "順時針 90 度旋轉器對拍完全正確！",
            "請在 9-6-4 練習題讀取 R, C 與矩陣並輸出順時針旋轉 90 度後的矩陣！",
        )

    def _check_964_chal(_g):
        return _check_io_problem(
            ("9.6.4", "挑戰"),
            [
                (["2 3", "1 2 3", "4 5 6"], ["3 6", "2 5", "1 4"]),
                (["3 2", "1 2", "3 4", "5 6"], ["2 4 6", "1 3 5"]),
            ],
            "逆時針 90 度旋轉器對拍完全正確！",
            "請在 9-6-4 挑戰題讀取 R, C 與矩陣並輸出逆時針旋轉 90 度後的矩陣！",
        )

    # 9-6-5
    def _check_965_demo(g):
        if g.get("demo_gd096") == [[4, 5, 6], [1, 2, 3]]:
            return True, "已執行 9-6-5 範例：連續幾何操作與動態尺寸維護！"
        if _latest_cell(cells, lambda c: "demo_gd096" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-6-5 範例：連續幾何操作與動態尺寸維護！"
        return False, "請先點擊 9-6-5 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_965_fill(g):
        expected = [[6, 5], [4, 3], [2, 1]]
        cell = _latest_cell(cells, lambda c: "mat" in c["top_names"] and ("next_mat" in c["top_names"] or "round_num" in c["top_names"]))
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("mat") == expected:
                return True, "動態更新矩陣尺寸連續旋轉填空正確！"
            return False, "請在 9-6-5 填空題填入 mat（curr_R = len(mat)、curr_C = len(mat[0])）！"
        if not cells and g.get("mat") == expected:
            return True, "動態更新矩陣尺寸連續旋轉填空正確！"
        return False, "請在 9-6-5 填空題完成填空並執行！"

    def _check_965_prac(_g):
        return _check_io_problem(
            ("9.6.5", "練習"),
            [
                (["2 3", "1 2 3", "4 5 6", "2", "0 1"], ["6 3", "5 2", "4 1"]),
                (["2 2", "1 2", "3 4", "1", "1"], ["3 4", "1 2"]),
            ],
            "指令驅動幾何變換引擎對拍完全正確！",
            "請在 9-6-5 練習題依序執行操作指令 0（順時針旋轉）與 1（垂直翻轉）並輸出！",
        )

    def _check_965_chal(_g):
        def _ast_ok(c):
            has_for = any(isinstance(n, ast.For) for n in ast.walk(c["tree"]))
            has_cmp = any(isinstance(op, (ast.Eq, ast.NotEq)) for n in ast.walk(c["tree"]) if isinstance(n, ast.Compare) for op in n.ops)
            consts = {n.value for n in ast.walk(c["tree"]) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
            return has_for and has_cmp and "Restored Perfectly" in consts and "Mismatch" in consts
        return _check_io_problem(
            ("9.6.5", "挑戰"),
            [
                (["2 3", "1 2 3", "4 5 6"], ["Restored Perfectly"]),
                (["2 2", "1 2", "3 4"], ["Restored Perfectly"]),
            ],
            "指令週期性 4 次旋轉還原檢驗對拍完全正確！",
            "請在 9-6-5 挑戰題連續旋轉 4 次並比對初始矩陣，輸出 Restored Perfectly 或 Mismatch！",
            extra_ast_ok=_ast_ok,
        )

    # 9-6-6
    def _check_966_demo(g):
        if g.get("demo_cg096") == [[1, 2, 3], [4, 5, 6]]:
            return True, "已執行 9-6-6 範例：APCS b266 逆操作還原演示！"
        if _latest_cell(cells, lambda c: "demo_cg096" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-6-6 範例：APCS b266 逆操作還原演示！"
        return False, "請先點擊 9-6-6 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_966_fill(g):
        expected = [[1, 2, 3], [4, 5, 6]]
        cell = _latest_cell(cells, lambda c: "gd37" in c["top_names"] and "ops096" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("gd37") == expected:
                return True, "APCS b266 逆推還原骨架填空正確！"
            return False, "請在 9-6-6 填空題補齊 ::-1 與 C！"
        if not cells and g.get("gd37") == expected:
            return True, "APCS b266 逆推還原骨架填空正確！"
        return False, "請在 9-6-6 填空題完成填空並執行！"

    def _check_966_prac(_g):
        return _check_io_problem(
            ("9.6.6", "練習"),
            [
                (["3 2 2", "6 3", "5 2", "4 1", "0 1"], ["2 3", "1 2 3", "4 5 6"]),
                (["2 2 1", "3 4", "1 2", "1"], ["2 2", "1 2", "3 4"]),
                (["3 2 2", "1 4", "2 5", "3 6", "1 0"], ["2 3", "1 2 3", "4 5 6"]),
            ],
            "APCS b266 單筆測資逆推還原對拍完全正確！",
            "請在 9-6-6 練習題倒序執行逆操作還原原始矩陣，先輸出尺寸再輸出內容！",
        )

    def _check_966_chal(_g):
        def _ast_ok(c):
            return any(isinstance(n, ast.While) for n in ast.walk(c["tree"])) or "stdin" in c["unparsed"]
        return _check_io_problem(
            ("9.6.6", "挑戰"),
            [
                (
                    ["3 2 2", "6 3", "5 2", "4 1", "0 1", "2 2 1", "3 4", "1 2", "1"],
                    ["2 3", "1 2 3", "4 5 6", "2 2", "1 2", "3 4"],
                ),
            ],
            "APCS b266 EOF 多筆測資逆推還原對拍完全正確！",
            "請在 9-6-6 挑戰題使用 while True + try/except EOFError 支援連續多筆測資逆推！",
            extra_ast_ok=_ast_ok,
        )

    # 題目檢驗清單：v2 新制 24 題（範例 25 + 填空 25 + 練習 25 + 挑戰 25 = 100）
    test_cases = [
        # 9-6-1 (5/5/5/5 = 20)
        ("9-6-1", "範例題", "執行範例：2x3 矩陣水平翻轉 (demo_flpph)", 5, ("demo_flpph",), _check_961_demo),
        ("9-6-1", "填空題", "原地交換完成水平翻轉 gd096", 5, ("gd096",), _check_961_fill),
        ("9-6-1", "練習題", "水平翻轉檢驗器", 5, (), _check_961_prac),
        ("9-6-1", "挑戰題", "水平鏡像對稱檢查員", 5, (), _check_961_chal),

        # 9-6-2 (4/4/4/4 = 16)
        ("9-6-2", "範例題", "執行範例：3x3 矩陣垂直翻轉 (demo_flppv)", 4, ("demo_flppv",), _check_962_demo),
        ("9-6-2", "填空題", "列交換原地垂直翻轉 brd096", 4, ("brd096",), _check_962_fill),
        ("9-6-2", "練習題", "垂直翻轉操作員", 4, (), _check_962_prac),
        ("9-6-2", "挑戰題", "垂直對稱性檢測", 4, (), _check_962_chal),

        # 9-6-3 (4/4/4/4 = 16)
        ("9-6-3", "範例題", "執行範例：2x3 矩陣轉置 (demo_trns)", 4, ("demo_trns",), _check_963_demo),
        ("9-6-3", "填空題", "二維轉置列表生成式 new_mat", 4, ("origin", "new_mat"), _check_963_fill),
        ("9-6-3", "練習題", "矩陣轉置產生器", 4, (), _check_963_prac),
        ("9-6-3", "挑戰題", "方陣原地轉置檢驗", 4, (), _check_963_chal),

        # 9-6-4 (4/4/4/4 = 16)
        ("9-6-4", "範例題", "執行範例：順時針旋轉 90 度 (demo_rcw)", 4, ("demo_rcw",), _check_964_demo),
        ("9-6-4", "填空題", "轉置加水平翻轉順時針旋轉 rotated", 4, ("A096", "rotated"), _check_964_fill),
        ("9-6-4", "練習題", "順時針 90 度旋轉器", 4, (), _check_964_prac),
        ("9-6-4", "挑戰題", "逆時針 90 度旋轉器", 4, (), _check_964_chal),

        # 9-6-5 (4/4/4/4 = 16)
        ("9-6-5", "範例題", "執行範例：連續操作動態尺寸 (demo_gd096)", 4, ("demo_gd096",), _check_965_demo),
        ("9-6-5", "填空題", "動態更新尺寸連續旋轉 2 次 mat", 4, ("mat",), _check_965_fill),
        ("9-6-5", "練習題", "指令驅動幾何變換引擎", 4, (), _check_965_prac),
        ("9-6-5", "挑戰題", "指令週期性 4 次旋轉還原檢驗", 4, (), _check_965_chal),

        # 9-6-6 (4/4/4/4 = 16)
        ("9-6-6", "範例題", "執行範例：APCS b266 逆操作還原 (demo_cg096)", 4, ("demo_cg096",), _check_966_demo),
        ("9-6-6", "填空題", "APCS b266 逆推還原骨架 gd37", 4, ("gd37", "ops096"), _check_966_fill),
        ("9-6-6", "練習題", "APCS b266 單筆測資逆推還原", 4, (), _check_966_prac),
        ("9-6-6", "挑戰題", "APCS b266 EOF 多筆測資逆推還原", 4, (), _check_966_chal),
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
        badge = '🏆 完美滿分！你已經徹底攻克二維陣列核心技術，具備 APCS 實戰高手水準！'
    elif total_score >= 80:
        badge = '🌟 優秀！觀念掌握非常扎實，稍微細心檢查即可登峰造極！'
    elif total_score >= 60:
        badge = '👍 及格！基本概念已建立，建議複習未通過的題目加強熟悉度！'
    else:
        badge = '💪 請再接再厲！建議回到上方微型階梯逐題操作並執行程式碼！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 9-6：矩陣幾何操作與逆推還原（APCS b266 專題） —— 自動評分報告")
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
        "unit": "9-6",
        "unit_title": "矩陣幾何操作與逆推還原（APCS b266 專題）",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_9_6.py",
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
auto_grade_unit_9_6()

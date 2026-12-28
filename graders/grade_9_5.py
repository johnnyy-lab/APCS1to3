# ==============================================================================
# 🧪 《PythAPCS123》單元 9-5：二維方陣與特殊走訪：對角線與棋盤規律 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_9_5.py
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
NOTEBOOK_FILE = "PythAPCS123_9-5_square_matrix_diagonals_and_patterns.ipynb"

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


def auto_grade_unit_9_5(env=None):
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
        return any(f"9.5.{i}" in src for i in range(1, 7))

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

    # 9-5-1
    def _check_951_demo(g):
        if g.get("demo_dgsum") == 60 and g.get("demo_delmn") == [10, 20, 30]:
            return True, "已執行 9-5-1 範例：主對角線走訪與總和計算！"
        if _latest_cell(cells, lambda c: "demo_dgsum" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-5-1 範例：主對角線走訪與總和計算！"
        return False, "請先點擊 9-5-1 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_951_fill(g):
        cell = _latest_cell(cells, lambda c: "brd095" in c["top_names"] and "max_val095" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("max_val095") == 92 and "92" in sb["_stdout"]:
                return True, "主對角線最大值搜尋填空正確！"
            return False, "請在 9-5-1 填空題補齊 N095 與 brd095[i][i]！"
        if not cells and g.get("max_val095") == 92:
            return True, "主對角線最大值搜尋填空正確！"
        return False, "請在 9-5-1 填空題完成填空並執行！"

    def _check_951_prac(_g):
        return _check_io_problem(
            ("9.5.1", "練習"),
            [
                (["3", "2 5 1", "9 3 7", "4 6 4"], ["24"]),
                (["2", "7 8", "9 6"], ["42"]),
            ],
            "主對角線元素乘積對拍完全正確！",
            "請在 9-5-1 練習題讀取 N 與 NxN 方陣並輸出主對角線乘積！",
        )

    def _check_951_chal(_g):
        return _check_io_problem(
            ("9.5.1", "挑戰"),
            [
                (["2", "1 0", "-5 3"], ["All Positive"]),
                (["2", "5 1", "2 0"], ["Contains Non-Positive"]),
                (["3", "1 2 3", "4 -1 6", "7 8 9"], ["Contains Non-Positive"]),
            ],
            "主對角線全正數檢查對拍完全正確！",
            "請在 9-5-1 挑戰題檢查主對角線是否全部 > 0，輸出 All Positive 或 Contains Non-Positive！",
        )

    # 9-5-2
    def _check_952_demo(g):
        if g.get("demo_mat3") == [[10, 20, 99], [40, 88, 60], [77, 80, 90]]:
            return True, "已執行 9-5-2 範例：副對角線座標規律走訪！"
        if _latest_cell(cells, lambda c: "demo_mat3" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-5-2 範例：副對角線座標規律走訪！"
        return False, "請先點擊 9-5-2 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_952_fill(g):
        cell = _latest_cell(cells, lambda c: "gd14" in c["top_names"] and "anti_sum" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("anti_sum") == 34 and "34" in sb["_stdout"]:
                return True, "副對角線元素總和填空正確！"
            return False, "請在 9-5-2 填空題補齊 N34 - 1 - i 與 gd14[i][col_index]！"
        if not cells and g.get("anti_sum") == 34:
            return True, "副對角線元素總和填空正確！"
        return False, "請在 9-5-2 填空題完成填空並執行！"

    def _check_952_prac(_g):
        return _check_io_problem(
            ("9.5.2", "練習"),
            [
                (["3", "10 20 85", "40 50 60", "15 80 90"], ["85 15"]),
                (["4", "1 2 3 9", "4 5 7 8", "2 6 1 0", "3 4 5 6"], ["9 3"]),
            ],
            "副對角線最大與最小值對拍完全正確！",
            "請在 9-5-2 練習題輸出副對角線的最大值與最小值（以空白分隔）！",
        )

    def _check_952_chal(_g):
        return _check_io_problem(
            ("9.5.2", "挑戰"),
            [
                (["3", "1 2 4", "3 6 5", "8 7 9"], ["3"]),
                (["3", "2 2 1", "2 3 2", "5 2 2"], ["0"]),
            ],
            "副對角線偶數個數統計對拍完全正確！",
            "請在 9-5-2 挑戰題統計副對角線上的偶數個數並輸出！",
        )

    # 9-5-3
    def _check_953_demo(g):
        if g.get("demo_x_sum") == 25:
            return True, "已執行 9-5-3 範例：X 形對角線中心防重複加總！"
        if _latest_cell(cells, lambda c: "demo_x_sum" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-5-3 範例：X 形對角線中心防重複加總！"
        return False, "請先點擊 9-5-3 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_953_fill(g):
        cell = _latest_cell(cells, lambda c: "gd17" in c["top_names"] and "total_x" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("total_x") == 45 and "45" in sb["_stdout"]:
                return True, "扣除法計算 X 形對角線不重複總和填空正確！"
            return False, "請在 9-5-3 填空題填入 center_idx 扣除重複中心點！"
        if not cells and g.get("total_x") == 45:
            return True, "扣除法計算 X 形對角線不重複總和填空正確！"
        return False, "請在 9-5-3 填空題完成填空並執行！"

    def _check_953_prac(_g):
        return _check_io_problem(
            ("9.5.3", "練習"),
            [
                (["3", "1 2 3", "4 5 6", "7 8 9"], ["20"]),
                (["4", "1 1 1 1", "1 1 1 1", "1 1 1 1", "1 1 1 1"], ["8"]),
            ],
            "X 形以外區域總和對拍完全正確！",
            "請在 9-5-3 練習題輸出不屬於 X 形對角線的所有元素總和！",
        )

    def _check_953_chal(_g):
        return _check_io_problem(
            ("9.5.3", "挑戰"),
            [
                (["3", "1 2 3", "4 5 6", "7 8 9"], ["0 2 0", "4 0 6", "0 8 0"]),
                (["4", "1 2 3 4", "5 6 7 8", "9 1 2 3", "4 5 6 7"], ["0 2 3 0", "5 0 0 8", "9 0 0 3", "0 5 6 0"]),
            ],
            "X 形重繪地圖對拍完全正確！",
            "請在 9-5-3 挑戰題將 X 形對角線格子替換為 0 並輸出整個方陣！",
        )

    # 9-5-4
    def _check_954_demo(g):
        if g.get("demo_usum") == 70:
            return True, "已執行 9-5-4 範例：動態滑動範圍走訪上三角區域！"
        if _latest_cell(cells, lambda c: "demo_usum" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-5-4 範例：動態滑動範圍走訪上三角區域！"
        return False, "請先點擊 9-5-4 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_954_fill(g):
        cell = _latest_cell(cells, lambda c: "gd20" in c["top_names"] and "lower_sum" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("lower_sum") == 210 and "210" in sb["_stdout"]:
                return True, "下三角矩陣走訪與總和填空正確！"
            return False, "請在 9-5-4 填空題補齊 r 與 gd20[r][c]！"
        if not cells and g.get("lower_sum") == 210:
            return True, "下三角矩陣走訪與總和填空正確！"
        return False, "請在 9-5-4 填空題完成填空並執行！"

    def _check_954_prac(_g):
        return _check_io_problem(
            ("9.5.4", "練習"),
            [
                (["3", "1 5 9", "2 3 7", "4 6 8"], ["21"]),
                (["4", "1 2 3 4", "5 6 7 8", "9 1 2 3", "4 5 6 7"], ["27"]),
            ],
            "嚴格上三角元素總和對拍完全正確！",
            "請在 9-5-4 練習題輸出嚴格上三角（r < c）元素總和！",
        )

    def _check_954_chal(_g):
        return _check_io_problem(
            ("9.5.4", "挑戰"),
            [
                (["3", "2 99 99", "5 4 99", "7 8 3"], ["7"]),
                (["2", "-5 99", "-3 -8"], ["-3"]),
                (["2", "2 9", "4 6"], ["-1"]),
            ],
            "下三角最大奇數搜尋（含負奇數與無奇數）對拍完全正確！",
            "請在 9-5-4 挑戰題找出下三角最大奇數（注意負奇數，無奇數輸出 -1）！",
        )

    # 9-5-5
    def _check_955_demo(g):
        expected = [[(r + c) % 2 for c in range(4)] for r in range(4)]
        if g.get("demo_b095") == expected:
            return True, "已執行 9-5-5 範例：4x4 黑白交錯棋盤矩陣！"
        if _latest_cell(cells, lambda c: "demo_b095" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-5-5 範例：4x4 黑白交錯棋盤矩陣！"
        return False, "請先點擊 9-5-5 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_955_fill(g):
        cell = _latest_cell(cells, lambda c: "mat095" in c["top_names"] and "evn_gd_sum" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("evn_gd_sum") == 250 and "250" in sb["_stdout"]:
                return True, "偶數格 (r + c) % 2 == 0 總和填空正確！"
            return False, "請在 9-5-5 填空題填入 r 與 c（(r + c) % 2 == 0）！"
        if not cells and g.get("evn_gd_sum") == 250:
            return True, "偶數格 (r + c) % 2 == 0 總和填空正確！"
        return False, "請在 9-5-5 填空題完成填空並執行！"

    def _check_955_prac(_g):
        return _check_io_problem(
            ("9.5.5", "練習"),
            [
                (["2 2", "5 3", "2 4"], ["4"]),
                (["3 3", "1 2 1", "2 1 2", "1 2 1"], ["-3"]),
            ],
            "黑白格權重差值計算對拍完全正確！",
            "請在 9-5-5 練習題輸出偶數格總和減奇數格總和！",
        )

    def _check_955_chal(_g):
        return _check_io_problem(
            ("9.5.5", "挑戰"),
            [
                (["3 4"], ["#.#.", ".#.#", "#.#."]),
                (["1 1"], ["#"]),
            ],
            "字元棋盤地圖印表機對拍完全正確！",
            "請在 9-5-5 挑戰題依 (r + c) % 2 緊密印出 # 與 . 棋盤！",
        )

    # 9-5-6
    def _check_956_demo(g):
        if g.get("demo_symm") is True:
            return True, "已執行 9-5-6 範例：方陣對稱性旗標檢驗！"
        if _latest_cell(cells, lambda c: "demo_symm" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-5-6 範例：方陣對稱性旗標檢驗！"
        return False, "請先點擊 9-5-6 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_956_fill(g):
        cell = _latest_cell(cells, lambda c: "A095" in c["top_names"] and "symmetric" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            has_sym_cmp = "A095[c][r]" in cell["clean"] and ("range(r+1,N43)" in cell["clean"] or "range(r+1,len(" in cell["clean"])
            if sb is not None and sb.get("symmetric") is True and has_sym_cmp:
                return True, "方陣對稱性檢驗填空正確！"
            return False, "請在 9-5-6 填空題補齊 range(r + 1, N43) 與 A095[c][r]！"
        if not cells and g.get("symmetric") is True:
            return True, "方陣對稱性檢驗填空正確！"
        return False, "請在 9-5-6 填空題完成填空並執行！"

    def _check_956_prac(_g):
        return _check_io_problem(
            ("9.5.6", "練習"),
            [
                (["3", "1 2 3", "2 5 6", "3 6 9"], ["Symmetric"]),
                (["3", "1 2 3", "4 5 6", "7 8 9"], ["Asymmetric"]),
                (["3", "1 2 3", "2 5 6", "3 9 9"], ["Asymmetric"]),
            ],
            "方陣對稱性判斷器對拍完全正確！",
            "請在 9-5-6 練習題判斷方陣是否對稱，輸出 Symmetric 或 Asymmetric！",
        )

    def _check_956_chal(_g):
        return _check_io_problem(
            ("9.5.6", "挑戰"),
            [
                (["3", "1 2 3", "2 5 6", "3 6 9"], ["0"]),
                (["3", "1 2 3", "4 5 6", "3 9 8"], ["2"]),
            ],
            "不對稱元素對數計數對拍完全正確！",
            "請在 9-5-6 挑戰題計算嚴格上三角中 gd[r][c] != gd[c][r] 的對數！",
        )

    # 題目檢驗清單：v2 新制 24 題（範例 25 + 填空 25 + 練習 25 + 挑戰 25 = 100）
    test_cases = [
        # 9-5-1 (5/5/5/5 = 20)
        ("9-5-1", "範例題", "執行範例：主對角線走訪與總和 (demo_dgsum)", 5, ("demo_dgsum",), _check_951_demo),
        ("9-5-1", "填空題", "走訪 4x4 主對角線找最大值 max_val095", 5, ("brd095", "max_val095"), _check_951_fill),
        ("9-5-1", "練習題", "主對角線元素乘積計算器", 5, (), _check_951_prac),
        ("9-5-1", "挑戰題", "主對角線全正數檢查員", 5, (), _check_951_chal),

        # 9-5-2 (4/4/4/4 = 16)
        ("9-5-2", "範例題", "執行範例：副對角線座標走訪 (demo_mat3)", 4, ("demo_mat3",), _check_952_demo),
        ("9-5-2", "填空題", "計算 4x4 副對角線元素總和 anti_sum", 4, ("gd14", "anti_sum"), _check_952_fill),
        ("9-5-2", "練習題", "副對角線最大與最小值探索", 4, (), _check_952_prac),
        ("9-5-2", "挑戰題", "副對角線偶數個數統計", 4, (), _check_952_chal),

        # 9-5-3 (4/4/4/4 = 16)
        ("9-5-3", "範例題", "執行範例：X 形對角線不重複和 (demo_x_sum)", 4, ("demo_x_sum",), _check_953_demo),
        ("9-5-3", "填空題", "扣除法計算 X 形對角線總和 total_x", 4, ("gd17", "total_x"), _check_953_fill),
        ("9-5-3", "練習題", "X 形以外的區域總和", 4, (), _check_953_prac),
        ("9-5-3", "挑戰題", "X 形重繪地圖（對角線改為 0）", 4, (), _check_953_chal),

        # 9-5-4 (4/4/4/4 = 16)
        ("9-5-4", "範例題", "執行範例：上三角區域走訪 (demo_usum)", 4, ("demo_usum",), _check_954_demo),
        ("9-5-4", "填空題", "走訪下三角矩陣計算總和 lower_sum", 4, ("gd20", "lower_sum"), _check_954_fill),
        ("9-5-4", "練習題", "嚴格上三角元素總和", 4, (), _check_954_prac),
        ("9-5-4", "挑戰題", "下三角最大奇數搜尋", 4, (), _check_954_chal),

        # 9-5-5 (4/4/4/4 = 16)
        ("9-5-5", "範例題", "執行範例：4x4 黑白交錯棋盤 (demo_b095)", 4, ("demo_b095",), _check_955_demo),
        ("9-5-5", "填空題", "偶數格 (r + c) % 2 == 0 總和 evn_gd_sum", 4, ("mat095", "evn_gd_sum"), _check_955_fill),
        ("9-5-5", "練習題", "黑白格權重差值計算", 4, (), _check_955_prac),
        ("9-5-5", "挑戰題", "字元棋盤地圖印表機 (# 與 .)", 4, (), _check_955_chal),

        # 9-5-6 (4/4/4/4 = 16)
        ("9-5-6", "範例題", "執行範例：方陣對稱性檢驗 (demo_symm)", 4, ("demo_symm",), _check_956_demo),
        ("9-5-6", "填空題", "填補方陣對稱性檢驗邏輯 symmetric", 4, ("A095", "symmetric"), _check_956_fill),
        ("9-5-6", "練習題", "方陣對稱性判斷器 (Symmetric/Asymmetric)", 4, (), _check_956_prac),
        ("9-5-6", "挑戰題", "不對稱元素對數計數", 4, (), _check_956_chal),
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
    print(" 📊 《PythAPCS123》單元 9-5：二維方陣與特殊走訪：對角線與棋盤規律 —— 自動評分報告")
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
        "unit": "9-5",
        "unit_title": "二維方陣與特殊走訪：對角線與棋盤規律",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_9_5.py",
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
auto_grade_unit_9_5()

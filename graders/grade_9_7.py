# ==============================================================================
# 🧪 《PythAPCS123》單元 9-7：二維網格導航：方向向量與相鄰探測（APCS e287 原型） —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_9_7.py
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
NOTEBOOK_FILE = "PythAPCS123_9-7_grid_navigation_direction_vectors_and_apcs_e287.ipynb"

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


def auto_grade_unit_9_7(env=None):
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

    def _run_cell_sandbox(cell, extra_inputs=None, pre_env=None):
        import io, copy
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
        if pre_env:
            for k, v in pre_env.items():
                sandbox[k] = copy.deepcopy(v)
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
        first = src.strip().splitlines()[0] if src.strip() else ""
        return any(f"9.7.{i}" in first for i in range(1, 7))

    def _match_tag(src, tag_keywords):
        first = src.strip().splitlines()[0] if src.strip() else ""
        return all(k in first for k in tag_keywords)

    def _match_cases(cell, cases, order_insensitive=False):
        for inp_lines, expect_lines in cases:
            sb = _run_cell_sandbox(cell, extra_inputs=inp_lines)
            if sb is None:
                return False
            got = sb["_lines"]
            if len(got) != len(expect_lines):
                return False
            for g_ln, e_ln in zip(got, expect_lines):
                gt, et = g_ln.split(), e_ln.split()
                if (sorted(gt) != sorted(et)) if order_insensitive else (gt != et):
                    return False
        return True

    def _eval_io_cases(cell, cases, extra_ast_ok=None, alt_cases_list=None, order_insensitive=False):
        if cell is None:
            return False
        if extra_ast_ok is not None and not extra_ast_ok(cell):
            return False
        if _match_cases(cell, cases, order_insensitive=order_insensitive):
            return True
        if alt_cases_list:
            for alt in alt_cases_list:
                if _match_cases(cell, alt, order_insensitive=order_insensitive):
                    return True
        return False

    def _check_io_problem(tag_keywords, cases, ok_msg, fail_msg, extra_ast_ok=None, alt_cases_list=None, order_insensitive=False):
        tagged_cell = _latest_cell(
            cells,
            lambda c: _match_tag(c["src"], tag_keywords) and _has_io(c["tree"]),
        )
        if tagged_cell is not None:
            if _eval_io_cases(tagged_cell, cases, extra_ast_ok=extra_ast_ok, alt_cases_list=alt_cases_list, order_insensitive=order_insensitive):
                return True, ok_msg
            return False, fail_msg
        for c in reversed(cells):
            if c["is_demo"] or not _has_io(c["tree"]) or _is_tagged(c["src"]):
                continue
            if _eval_io_cases(c, cases, extra_ast_ok=extra_ast_ok, alt_cases_list=alt_cases_list, order_insensitive=order_insensitive):
                return True, ok_msg
        return False, fail_msg

    # 9-7-1
    def _check_971_demo(g):
        if g.get("demo_upval") == 20 and g.get("demo_dv097") == 80 and g.get("demo_lval") == 40 and g.get("demo_rv097") == 60:
            return True, "已執行 9-7-1 範例：手動計算四方向鄰居數值！"
        if _latest_cell(cells, lambda c: "demo_gd097" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-7-1 範例：手動計算四方向鄰居數值！"
        return False, "請先點擊 9-7-1 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_971_fill(g):
        cell = _latest_cell(cells, lambda c: "mat097" in c["top_names"] and "sum_cross" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if (
                sb is not None
                and sb.get("sum_cross") == 52
                and sb.get("val_down") == 18
                and sb.get("val_left") == 12
                and sb.get("val_right") == 14
            ):
                return True, "十字相鄰四格座標偏移填空正確！"
            return False, "請在 9-7-1 填空題補齊 r + 1、c - 1 與 c + 1！"
        if not cells and g.get("sum_cross") == 52:
            return True, "十字相鄰四格座標偏移填空正確！"
        return False, "請在 9-7-1 填空題完成填空並執行！"

    def _check_971_prac(_g):
        return _check_io_problem(
            ("9.7.1", "練習"),
            [
                (["1 1 1 1 1", "1 2 9 4 1", "1 8 5 6 1", "1 1 7 3 1", "1 1 1 1 1", "2 2"], ["9"]),
                (["10 20 30 40 50", "11 12 13 14 15", "21 22 23 24 25", "31 32 33 34 35", "41 42 43 44 45", "1 1"], ["22"]),
                (["1 1 1 1 1", "1 1 2 1 1", "1 3 99 4 1", "1 1 1 1 1", "1 1 1 1 1", "2 2"], ["4"]),
            ],
            "十字相鄰最大值尋找對拍完全正確！",
            "請在 9-7-1 練習題讀取 5x5 網格與 (r, c)，輸出上下左右四鄰居最大值！",
        )

    def _check_971_chal(_g):
        return _check_io_problem(
            ("9.7.1", "挑戰"),
            [
                (["1 1 1 1 1", "1 1 2 1 1", "1 4 9 6 1", "1 1 8 1 1", "1 1 1 1 1", "2 2"], ["4"]),
                (["2 2 2 2 2", "2 2 1 2 2", "2 3 8 5 2", "2 2 7 2 2", "2 2 2 2 2", "2 2"], ["0"]),
            ],
            "十字相鄰偶數計數對拍完全正確！",
            "請在 9-7-1 挑戰題統計 (r, c) 上下左右 4 個鄰居中的偶數個數！",
        )

    # 9-7-2
    def _check_972_demo(g):
        if g.get("demo_dr") == [-1, 1, 0, 0] and g.get("demo_dc") == [0, 0, -1, 1]:
            return True, "已執行 9-7-2 範例：方向向量陣列四鄰居走訪！"
        if _latest_cell(cells, lambda c: "demo_gd6" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-7-2 範例：方向向量陣列四鄰居走訪！"
        return False, "請先點擊 9-7-2 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_972_fill(g):
        cell = _latest_cell(cells, lambda c: "dr" in c["top_names"] and "dc" in c["top_names"] and "順時針方向" in c["src"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            out = sb["_stdout"] if sb else ""
            if (
                sb is not None
                and sb.get("dc") == [0, 1, 0, -1]
                and all(pos in out for pos in ("(1, 2)", "(2, 3)", "(3, 2)", "(2, 1)"))
            ):
                return True, "順時針方向向量 dc 與新座標生成填空正確！"
            return False, "請在 9-7-2 填空題補齊 -1、d 與 d！"
        if not cells and g.get("dr") == [-1, 0, 1, 0] and g.get("dc") == [0, 1, 0, -1]:
            return True, "順時針方向向量 dc 與新座標生成填空正確！"
        return False, "請在 9-7-2 填空題完成填空並執行！"

    def _check_972_prac(_g):
        return _check_io_problem(
            ("9.7.2", "練習"),
            [
                (["1 2 3 4", "5 6 7 8", "9 1 2 3", "4 5 6 7", "1 1"], ["15"]),
                (["10 10 10 10", "20 30 40 50", "60 70 80 90", "15 25 35 45", "2 2"], ["235"]),
            ],
            "方向向量四鄰居總和計算器對拍完全正確！",
            "請在 9-7-2 練習題用方向向量走訪 4x4 網格並輸出四鄰居總和！",
        )

    def _check_972_chal(_g):
        return _check_io_problem(
            ("9.7.2", "挑戰"),
            [
                (["1 2 3 4", "5 6 7 8", "9 1 2 3", "4 5 6 7", "1 1"], ["1"]),
                (["9 9 9 9", "9 5 4 9", "9 8 1 3", "9 9 7 9", "2 2"], ["3"]),
            ],
            "方向向量四鄰居極小值搜尋對拍完全正確！",
            "請在 9-7-2 挑戰題用方向向量找出 4x4 網格四鄰居最小值！",
        )

    # 9-7-3
    def _check_973_demo(g):
        if g.get("demo_vnghb") == [40, 20]:
            return True, "已執行 9-7-3 範例：左上角邊界防護安全探測！"
        if _latest_cell(cells, lambda c: "demo_vnghb" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-7-3 範例：左上角邊界防護安全探測！"
        return False, "請先點擊 9-7-3 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_973_fill(g):
        cell = _latest_cell(cells, lambda c: "gd43" in c["top_names"] and "vld_cnt" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("vld_cnt") == 2 and "R097" in cell["unparsed"] and "C097" in cell["unparsed"]:
                return True, "邊界防護判斷條件 0 <= nr < R097 and 0 <= nc < C097 填空正確！"
            return False, "請在 9-7-3 填空題補齊 R097 與 C097！"
        if not cells and g.get("vld_cnt") == 2:
            return True, "邊界防護判斷條件填空正確！"
        return False, "請在 9-7-3 填空題完成填空並執行！"

    def _check_973_prac(_g):
        return _check_io_problem(
            ("9.7.3", "練習"),
            [
                (["3 3", "10 20 30", "40 50 60", "70 80 90", "0 0"], ["30"]),
                (["2 3", "1 2 3", "4 5 6", "0 1"], ["3"]),
            ],
            "全地圖安全鄰居整數平均值對拍完全正確！",
            "請在 9-7-3 練習題加入邊界防護並輸出合法四鄰居的整數平均值！",
        )

    def _check_973_chal(_g):
        return _check_io_problem(
            ("9.7.3", "挑戰"),
            [
                (["3 3", "1 2 3", "4 99 6", "7 8 9"], ["40"]),
                (["1 1", "7"], ["7"]),
                (["2 3", "1 2 3", "4 5 6"], ["21"]),
            ],
            "邊界外圍總和統計員對拍完全正確！",
            "請在 9-7-3 挑戰題計算最外圍邊界格子總和（注意 1x1 不可重複計算）！",
        )

    # 9-7-4
    def _check_974_demo(g):
        if g.get("demo_mncnt") == 4:
            return True, "已執行 9-7-4 範例：踩地雷八方向地雷統計！"
        if _latest_cell(cells, lambda c: "demo_mncnt" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-7-4 範例：踩地雷八方向地雷統計！"
        return False, "請先點擊 9-7-4 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_974_fill(g):
        cell = _latest_cell(cells, lambda c: "brd097" in c["top_names"] and "cnt10" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if (
                sb is not None
                and sb.get("cnt10") == 0
                and "range(8)" in cell["clean"]
                and "==1" in cell["clean"]
            ):
                return True, "八方向地雷掃描 logic (range(8) 與 == 1) 填空正確！"
            return False, "請在 9-7-4 填空題填入 8 與 1（range(8) 與 brd097[nr][nc] == 1）！"
        if not cells and g.get("cnt10") == 0 and g.get("R21") == 3:
            return True, "八方向地雷掃描填空正確！"
        return False, "請在 9-7-4 填空題完成填空並執行！"

    def _check_974_prac(_g):
        return _check_io_problem(
            ("9.7.4", "練習"),
            [
                (["3 3", "1 0 1", "0 0 0", "1 0 1", "1 1"], ["4"]),
                (["3 4", "1 1 0 0", "0 1 0 1", "0 0 1 0", "0 0"], ["2"]),
            ],
            "踩地雷八方向計數器對拍完全正確！",
            "請在 9-7-4 練習題統計周圍 8 格地雷總數（不計入自身）！",
        )

    def _check_974_chal(_g):
        return _check_io_problem(
            ("9.7.4", "挑戰"),
            [
                (["3 3", "9 1 5", "1 2 1", "8 1 8"], ["4"]),
                (["2 2", "5 5", "1 1"], ["0"]),
            ],
            "八方向區域最高峰計數對拍完全正確！",
            "請在 9-7-4 挑戰題統計嚴格大於八方向鄰居的區域最高峰個數！",
        )

    # 9-7-5
    def _check_975_demo(g):
        if g.get("demo_bstnr") == 0 and g.get("demo_bstnc") == 1 and g.get("demo_mnval") == 4:
            return True, "已執行 9-7-5 範例：貪婪單步前進挑選未訪最小鄰居！"
        if _latest_cell(cells, lambda c: "demo_v097" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-7-5 範例：貪婪單步前進挑選未訪最小鄰居！"
        return False, "請先點擊 9-7-5 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_975_fill(g):
        expected = [[True, True], [False, False]]
        cell = _latest_cell(cells, lambda c: "vstd" in c["top_names"] and "nr" in c["top_names"] and "nc" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("vstd") == expected:
                return True, "未拜訪狀態檢查與標記 vstd 填空正確！"
            return False, "請在 9-7-5 填空題補齊 True、nr 與 nc！"
        if not cells and g.get("vstd") == expected:
            return True, "未拜訪狀態檢查與標記 vstd 填空正確！"
        return False, "請在 9-7-5 填空題完成填空並執行！"

    def _check_975_prac(_g):
        return _check_io_problem(
            ("9.7.5", "練習"),
            [
                (["10 4 30", "20 2 5", "70 8 90"], ["2 4 10"]),
                (["9 8 7", "6 1 2", "5 4 3"], ["1 2 3"]),
            ],
            "二步貪婪前進路徑對拍完全正確！",
            "請在 9-7-5 練習題從 (1, 1) 出發執行 2 步貪婪前進並印出 3 個數值！",
        )

    def _check_975_chal(_g):
        def _ast_ok(c):
            has_for = any(isinstance(n, ast.For) for n in ast.walk(c["tree"]))
            has_cmp = any(isinstance(n, ast.Compare) for n in ast.walk(c["tree"]))
            consts = {n.value for n in ast.walk(c["tree"]) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
            return has_for and has_cmp and "Can Move" in consts and "Trapped" in consts
        cell = _latest_cell(cells, lambda c: _match_tag(c["src"], ("9.7.5", "挑戰")) and _has_io(c["tree"]))
        if cell is None:
            cell = _latest_cell(cells, lambda c: not _is_tagged(c["src"]) and _has_io(c["tree"]) and _ast_ok(c))
        if cell is None or not _ast_ok(cell):
            return False, "請在 9-7-5 挑戰題檢查四方向鄰居是否皆無法通行，並輸出 Can Move 或 Trapped！"
        sb = _run_cell_sandbox(cell, extra_inputs=["1 2 3", "4 5 6", "7 8 9", "1 1"])
        if sb is not None and sb["_lines"] in (["Can Move"], ["Trapped"]):
            return True, f"四面楚歌停機檢驗邏輯正確（本次輸出：{sb['_lines'][0]}）！"
        return False, "請確認輸出為單行 Can Move 或 Trapped！"

    # 9-7-6
    def _check_976_demo(g):
        if g.get("demo_tp097") == 239:
            return True, "已執行 9-7-6 範例：APCS e287 機器人尋路全流程！"
        if _latest_cell(cells, lambda c: "demo_tp097" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-7-6 範例：APCS e287 機器人尋路全流程！"
        return False, "請先點擊 9-7-6 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_976_fill(g):
        cell = _latest_cell(cells, lambda c: "best_r" in c["top_names"] and "min_val4" in c["top_names"] and "tot097" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell, pre_env={"visited": [[False, False], [False, False]]})
            if (
                sb is not None
                and sb.get("tot097") == 6
                and sb.get("visited")[0][1] is True
                and sb.get("curr_r") == 0
                and sb.get("curr_c") == 1
            ):
                return True, "APCS e287 停機判定與累加片段填空正確！"
            return False, "請在 9-7-6 填空題補齊 min_val4 與 True！"
        if not cells and g.get("tot097") == 6:
            return True, "APCS e287 停機判定與累加片段填空正確！"
        return False, "請在 9-7-6 填空題完成填空並執行！"

    def _check_976_prac(_g):
        return _check_io_problem(
            ("9.7.6", "練習"),
            [
                (["3 4", "2 5 8 9", "7 1 6 3", "4 0 5 2"], ["19"]),
                (["1 3", "3 1 2"], ["3"]),
                (["3 3", "10 4 30", "20 2 5", "70 8 90"], ["239"]),
            ],
            "APCS e287 機器人的路徑真題對拍完全正確！",
            "請在 9-7-6 練習題實作 APCS e287：從全圖最小值出發每次走未訪最小鄰格並輸出總點數！",
        )

    def _check_976_chal(_g):
        return _check_io_problem(
            ("9.7.6", "挑戰"),
            [
                (["3 4", "2 5 8 9", "7 1 6 3", "4 0 5 2"], ["19", "6"]),
                (["1 3", "3 1 2"], ["3", "2"]),
            ],
            "APCS e287 總點數與踩過格數對拍完全正確！",
            "請在 9-7-6 挑戰題分兩行輸出總點數與踩過的格數（含起點）！",
        )

    # 題目檢驗清單：v2 新制 24 題（範例 25 + 填空 25 + 練習 25 + 挑戰 25 = 100）
    test_cases = [
        # 9-7-1 (5/5/5/5 = 20)
        ("9-7-1", "範例題", "執行範例：手動計算四方向鄰居數值", 5, ("demo_upval", "demo_dv097", "demo_lval", "demo_rv097"), _check_971_demo),
        ("9-7-1", "填空題", "中心點 (2, 2) 四鄰居座標偏移 mat097", 5, ("mat097", "sum_cross"), _check_971_fill),
        ("9-7-1", "練習題", "十字相鄰極值尋找", 5, (), _check_971_prac),
        ("9-7-1", "挑戰題", "十字相鄰偶數計數", 5, (), _check_971_chal),

        # 9-7-2 (4/4/4/4 = 16)
        ("9-7-2", "範例題", "執行範例：方向向量陣列四鄰居走訪", 4, ("demo_dr", "demo_dc"), _check_972_demo),
        ("9-7-2", "填空題", "順時針方向向量 dc 與新座標生成", 4, ("dr", "dc"), _check_972_fill),
        ("9-7-2", "練習題", "方向向量總和計算器", 4, (), _check_972_prac),
        ("9-7-2", "挑戰題", "方向向量極小值搜尋", 4, (), _check_972_chal),

        # 9-7-3 (4/4/4/4 = 16)
        ("9-7-3", "範例題", "執行範例：左上角邊界防護探測", 4, ("demo_vnghb",), _check_973_demo),
        ("9-7-3", "填空題", "邊界守護判斷條件 R097 與 C097", 4, ("gd43", "vld_cnt"), _check_973_fill),
        ("9-7-3", "練習題", "全地圖安全鄰居整數平均值", 4, (), _check_973_prac),
        ("9-7-3", "挑戰題", "邊界外圍總和統計員", 4, (), _check_973_chal),

        # 9-7-4 (4/4/4/4 = 16)
        ("9-7-4", "範例題", "執行範例：踩地雷八方向地雷統計", 4, ("demo_mncnt",), _check_974_demo),
        ("9-7-4", "填空題", "八方向地雷掃描 logic (range(8), == 1)", 4, ("brd097", "cnt10"), _check_974_fill),
        ("9-7-4", "練習題", "踩地雷八方向計數器", 4, (), _check_974_prac),
        ("9-7-4", "挑戰題", "八方向區域最高峰計數", 4, (), _check_974_chal),

        # 9-7-5 (4/4/4/4 = 16)
        ("9-7-5", "範例題", "執行範例：貪婪單步前進挑選未訪最小鄰居", 4, ("demo_bstnr", "demo_bstnc", "demo_mnval"), _check_975_demo),
        ("9-7-5", "填空題", "未拜訪狀態檢查與標記 vstd", 4, ("vstd",), _check_975_fill),
        ("9-7-5", "練習題", "二步貪婪前進路徑", 4, (), _check_975_prac),
        ("9-7-5", "挑戰題", "四面楚歌停機檢驗", 4, (), _check_975_chal),

        # 9-7-6 (4/4/4/4 = 16)
        ("9-7-6", "範例題", "執行範例：APCS e287 尋路全流程模擬", 4, ("demo_tp097",), _check_976_demo),
        ("9-7-6", "填空題", "APCS e287 停機判定與累加片段", 4, ("tot097",), _check_976_fill),
        ("9-7-6", "練習題", "APCS e287 機器人的路徑真題實戰", 4, (), _check_976_prac),
        ("9-7-6", "挑戰題", "APCS e287 總點數與踩過格數輸出", 4, (), _check_976_chal),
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
    print(" 📊 《PythAPCS123》單元 9-7：二維網格導航：方向向量與相鄰探測（APCS e287 原型） —— 自動評分報告")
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
        "unit": "9-7",
        "unit_title": "二維網格導航：方向向量與相鄰探測（APCS e287 原型）",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_9_7.py",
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
auto_grade_unit_9_7()

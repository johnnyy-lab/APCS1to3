# ==============================================================================
# 🧪 《PythAPCS123》單元 9-1：二維陣列概念與座標元素存取 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_9_1.py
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
NOTEBOOK_FILE = "PythAPCS123_9-1_2d_array_concept_and_coordinate_access.ipynb"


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


def auto_grade_unit_9_1(env=None):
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
        if cell is None:
            return None
        lines = []
        inp_iter = iter(extra_inputs or [])

        def _fake_print(*args, sep=" ", end="\n", **_kwargs):
            lines.append(sep.join(str(a) for a in args) + end)

        def _fake_input(_prompt=""):
            return next(inp_iter)

        sandbox = {"__name__": "__grader_sandbox__", "print": _fake_print}
        if extra_inputs is not None:
            sandbox["input"] = _fake_input
        try:
            exec(compile(cell["tree"], "<cell>", "exec"), sandbox)
        except BaseException:
            return None
        sandbox["_stdout"] = "".join(lines)
        sandbox["_lines"] = [ln for ln in "".join(lines).splitlines() if ln.strip()]
        return sandbox

    def _has_call(tree, name):
        return any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == name
            for node in ast.walk(tree)
        )

    def _is_2d_list(obj, rows=None, cols=None, elem_types=None):
        if not isinstance(obj, list) or not obj:
            return False
        if rows is not None and len(obj) != rows:
            return False
        for row in obj:
            if not isinstance(row, list):
                return False
            if cols is not None and len(row) != cols:
                return False
            if elem_types is not None:
                for it in row:
                    if not isinstance(it, elem_types) or isinstance(it, bool):
                        return False
        return True

    def _has_sub_assign(tree):
        return any(
            isinstance(node, ast.Assign)
            and any(isinstance(sub, ast.Subscript) for t in node.targets for sub in ast.walk(t))
            for node in ast.walk(tree)
        )

    def _has_print_stmt(tree):
        return _has_call(tree, "print")

    def _check_911_demo(g):
        obj = g.get("demo_sc091")
        if _is_2d_list(obj, 3, 3, int):
            return True, "已執行 9-1-1 範例：觀察 3x3 成績表二維陣列結構！"
        if _latest_cell(cells, lambda c: "demo_sc091" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-1-1 範例：觀察 3x3 成績表二維陣列結構！"
        return False, "請先點擊 9-1-1 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_911_fill(g):
        expected = [["小明", "小華"], ["小美", "小強"], ["大牛", "小英"]]
        cell = _latest_cell(cells, lambda c: "seating" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("seating") == expected:
                return True, "seating 3x2 座位表填空完全正確！"
            return False, "請補齊 9-1-1 填空題 seating 中的 \"小美\" 與 \"小英\"！"
        if not cells and g.get("seating") == expected:
            return True, "seating 3x2 座位表填空完全正確！"
        return False, "請在 9-1-1 填空題完成 seating 3x2 座位表宣告並執行！"

    def _check_911_prac(_g):
        cell = _latest_cell(cells, lambda c: "grid" in c["top_names"] and "gd" not in c["top_names"])
        sb = _run_cell_sandbox(cell)
        if sb is None or not _is_2d_list(sb.get("grid"), 2, 3, int):
            return False, "請在 9-1-1 練習題建立 2x3 整數二維陣列 grid 並分別印出第 0 列與第 1 列！"
        gr = sb["grid"]
        out = sb["_stdout"]
        if str(gr[0]) in out and str(gr[1]) in out:
            return True, "grid 2x3 整數陣列建立與兩列輸出完全正確！"
        return False, "請使用 print(grid[0]) 與 print(grid[1]) 分別印出第 0 列與第 1 列！"

    def _check_911_chal(_g):
        cell = _latest_cell(cells, lambda c: "bus_seats" in c["top_names"])
        sb = _run_cell_sandbox(cell)
        if sb is None:
            return False, "請在 9-1-1 挑戰題宣告 2x4 字串二維陣列 bus_seats 並印出兩排座位！"
        bs = sb.get("bus_seats")
        if _is_2d_list(bs, 2, 4, str) and all(s.strip() for row in bs for s in row) and sb["_lines"]:
            return True, "2x4 巴士座位陣列 bus_seats 宣告與印出正確！"
        return False, "請確認 bus_seats 為 2 列 4 行的非空字串二維陣列，並印出兩排座位！"

    def _check_912_demo(g):
        obj = g.get("demo_tbl")
        if _is_2d_list(obj, 2, 4, int):
            return True, "已執行 9-1-2 範例：量測 2x4 矩陣尺寸！"
        if _latest_cell(cells, lambda c: "demo_tbl" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-1-2 範例：量測 2x4 矩陣尺寸！"
        return False, "請先點擊 9-1-2 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_912_fill(g):
        cell = _latest_cell(cells, lambda c: "tot_clls" in c["top_names"] and "R091" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if (
                sb is not None
                and sb.get("R091") == 3
                and sb.get("C091") == 4
                and sb.get("tot_clls") == 12
                and "len(map_data)" in cell["clean"]
                and "len(map_data[0])" in cell["clean"]
            ):
                return True, "R091、C091 與 tot_clls 尺寸測量填空正確！"
            return False, "請在 9-1-2 填空題填入 map_data 以計算 len(map_data) 與 len(map_data[0])！"
        if not cells and g.get("R091") == 3 and g.get("C091") == 4 and g.get("tot_clls") == 12:
            return True, "R091、C091 與 tot_clls 尺寸測量填空正確！"
        return False, "請在 9-1-2 填空題填入 map_data 並點擊播放鍵執行！"

    def _check_912_prac(_g):
        cell = _latest_cell(cells, lambda c: "matrix" in c["top_names"] and _has_print_stmt(c["tree"]) and "R4" in c["top_names"])
        if cell is None:
            cell = _latest_cell(cells, lambda c: "matrix" in c["top_names"] and _has_print_stmt(c["tree"]) and "維度" in c["src"])
        sb = _run_cell_sandbox(cell)
        if sb is None or not _is_2d_list(sb.get("matrix")):
            return False, "請在 9-1-2 練習題計算 matrix 的 R4、C4 並輸出「維度: R4列C4行, 總數: 總數值」！"
        m = sb["matrix"]
        r, c = len(m), len(m[0])
        if "R4" in sb and "C4" in sb and (sb["R4"] != r or sb["C4"] != c):
            return False, "R4 或 C4 計算結果與 matrix 實際維度不符！"
        out = sb["_stdout"].replace(" ", "")
        if f"維度:{r}列{c}行" in out and f"總數:{r * c}" in out:
            return True, f"矩陣維度計算與格式化輸出正確（{r}列{c}行, 總數: {r * c}）！"
        return False, f"請確認輸出包含「維度: {r}列{c}行, 總數: {r * c}」！"

    def _check_912_chal(_g):
        def _pred(c):
            if not _has_print_stmt(c["tree"]):
                return False
            has_eq = any(isinstance(op, ast.Eq) for node in ast.walk(c["tree"]) if isinstance(node, ast.Compare) for op in node.ops)
            return has_eq and ("方陣網格" in c["unparsed"] or ("len(" in c["clean"] and "8" in c["unparsed"]))
        cell = _latest_cell(cells, _pred)
        sb = _run_cell_sandbox(cell)
        if sb is None:
            return False, "請在 9-1-2 挑戰題測量 8x8 棋盤尺寸，比較 R == C 並輸出「方陣網格: True」！"
        out = sb["_stdout"]
        if "方陣網格: True" in out or "方陣網格: False" in out:
            return True, "8x8 棋盤方陣判定邏輯正確！"
        return False, "請判斷列數與行數是否相等，並輸出「方陣網格: True」或「方陣網格: False」！"

    def _check_913_demo(g):
        obj = g.get("demo_sc9")
        if _is_2d_list(obj, 3, 3, int):
            return True, "已執行 9-1-3 範例：整列提取與一維技能複用！"
        if _latest_cell(cells, lambda c: "demo_sc9" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-1-3 範例：整列提取與一維技能複用！"
        return False, "請先點擊 9-1-3 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_913_fill(g):
        expected_row = ["David", "Eva", "Frank"]
        cell = _latest_cell(cells, lambda c: "row_1" in c["top_names"] and "student" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("row_1") == expected_row and sb.get("student") == "Frank":
                return True, "整列 row_1 與單格 student 提取填空正確！"
            return False, "請在 9-1-3 填空題填入正確索引：classroom[1] 與 classroom[1][2]！"
        if not cells and g.get("row_1") == expected_row and g.get("student") == "Frank":
            return True, "整列 row_1 與單格 student 提取填空正確！"
        return False, "請在 9-1-3 填空題完成 row_1 與 student 提取並執行！"

    def _check_913_prac(_g):
        cell = _latest_cell(cells, lambda c: "grades" in c["top_names"] and _has_print_stmt(c["tree"]))
        sb = _run_cell_sandbox(cell)
        if sb is None or not _is_2d_list(sb.get("grades"), elem_types=int) or len(sb["grades"]) < 3 or len(sb["grades"][0]) < 2:
            return False, "請在 9-1-3 練習題計算 sum(grades[0]) 並印出 grades[2][1]！"
        gr = sb["grades"]
        out = sb["_stdout"]
        if (
            _has_call(cell["tree"], "sum")
            and "[2][1]" in cell["clean"]
            and str(sum(gr[0])) in out
            and str(gr[2][1]) in out
        ):
            return True, "第 0 列總和與 grades[2][1] 取值輸出正確！"
        return False, "請使用 sum(grades[0]) 印出第 0 列總和，並印出 grades[2][1]！"

    def _check_913_chal(_g):
        cell = _latest_cell(cells, lambda c: "items" in c["top_names"] and _has_print_stmt(c["tree"]))
        sb = _run_cell_sandbox(cell)
        if sb is None or not _is_2d_list(sb.get("items")) or len(sb["items"]) < 2:
            return False, "請在 9-1-3 挑戰題印出 items[1] 長度並檢查 \"芭樂\" 是否在 items[1] 中！"
        has_in = any(isinstance(op, ast.In) for node in ast.walk(cell["tree"]) if isinstance(node, ast.Compare) for op in node.ops)
        out = sb["_stdout"]
        row1 = sb["items"][1]
        if _has_call(cell["tree"], "len") and has_in and str(len(row1)) in out and str("芭樂" in row1) in out:
            return True, "items[1] 長度統計與 \"芭樂\" 成員檢查正確！"
        return False, "請使用 len(items[1]) 印出長度，並用 \"芭樂\" in items[1] 印出布林結果！"

    def _check_914_demo(g):
        obj = g.get("demo_grid")
        if _is_2d_list(obj, 3, 3, int):
            return True, "已執行 9-1-4 範例：九宮格精準座標定位！"
        if _latest_cell(cells, lambda c: "demo_grid" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-1-4 範例：九宮格精準座標定位！"
        return False, "請先點擊 9-1-4 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_914_fill(g):
        expected = ["X", "O", "O", "X"]
        cell = _latest_cell(cells, lambda c: "corners" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("corners") == expected:
                return True, "井字棋盤四角座標 corners 填空正確！"
            return False, "請在 9-1-4 填空題填入四個角落索引：(0,0)、(0,2)、(2,0)、(2,2)！"
        if not cells and g.get("corners") == expected:
            return True, "井字棋盤四角座標 corners 填空正確！"
        return False, "請在 9-1-4 填空題完成 corners 宣告並執行！"

    def _check_914_prac(_g):
        cell = _latest_cell(cells, lambda c: "matrix_data" in c["top_names"] and ("corner_sum" in c["top_names"] or _has_print_stmt(c["tree"])))
        sb = _run_cell_sandbox(cell)
        if sb is None or not _is_2d_list(sb.get("matrix_data"), 3, 3, int):
            return False, "請在 9-1-4 練習題計算 matrix_data 四角落總和 corner_sum 並印出！"
        md = sb["matrix_data"]
        expected = md[0][0] + md[0][-1] + md[-1][0] + md[-1][-1]
        if sb.get("corner_sum") == expected or str(expected) in sb["_stdout"]:
            return True, f"四角落元素加總計算正確（{expected}）！"
        return False, f"請確認計算 matrix_data 四角落加總（預期 {expected}）！"

    def _check_914_chal(_g):
        needed = ("[1][1]", "[0][1]", "[2][1]", "[1][0]", "[1][2]")
        cell = _latest_cell(cells, lambda c: _has_print_stmt(c["tree"]) and all(k in c["clean"] for k in needed))
        sb = _run_cell_sandbox(cell)
        if sb is None:
            return False, "請在 9-1-4 挑戰題加總 3x3 矩陣十字五格 (1,1), (0,1), (2,1), (1,0), (1,2) 並印出！"
        mats = [v for k, v in sb.items() if not k.startswith("_") and _is_2d_list(v, 3, 3, int)]
        if mats:
            m = mats[0]
            expected = m[1][1] + m[0][1] + m[2][1] + m[1][0] + m[1][2]
            if str(expected) in sb["_stdout"]:
                return True, f"十字中心五格加總正確（{expected}）！"
            return False, f"十字中心五格總和應為 {expected}，請檢查索引與加總公式！"
        return False, "請宣告 3x3 整數矩陣並印出十字五格總和！"

    def _check_915_demo(g):
        obj = g.get("demo_brd")
        if _is_2d_list(obj, 3, 3, str) and obj[1][1] == "X" and obj[0][2] == "O":
            return True, "已執行 9-1-5 範例：原地修改網格內容！"
        if _latest_cell(cells, lambda c: "demo_brd" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-1-5 範例：原地修改網格內容！"
        return False, "請先點擊 9-1-5 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_915_fill(g):
        cell = _latest_cell(cells, lambda c: "invn" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and _is_2d_list(sb.get("invn"), 2, 3, int) and sb["invn"][0][1] == 50:
                return True, "庫存網格 invn[0][1] = 50 填空正確！"
            return False, "請在 9-1-5 填空題將索引補齊為 invn[0][1] = 50！"
        if not cells and _is_2d_list(g.get("invn"), 2, 3, int) and g["invn"][0][1] == 50:
            return True, "庫存網格 invn[0][1] = 50 填空正確！"
        return False, "請在 9-1-5 填空題完成 invn[0][1] = 50 並執行！"

    def _check_915_prac(_g):
        cell = _latest_cell(cells, lambda c: "gd" in c["top_names"] and _has_sub_assign(c["tree"]) and _has_print_stmt(c["tree"]))
        sb = _run_cell_sandbox(cell)
        if sb is None or not _is_2d_list(sb.get("gd"), 3, 3, int):
            return False, "請在 9-1-5 練習題對 3x3 陣列 gd 執行三處原地修改並分別印出三列！"
        gd = sb["gd"]
        non_zero = sum(1 for row in gd for v in row if v != 0)
        if non_zero >= 3 and len(sb["_lines"]) >= 3 and all(str(row) in sb["_stdout"] for row in gd):
            return True, "3x3 陣列 gd 三處原地修改與輸出完全正確！"
        return False, "請將 gd 三處元素原地修改並印出修改後的三列！"

    def _check_915_chal(_g):
        def _pred(c):
            return _has_sub_assign(c["tree"]) and _has_print_stmt(c["tree"]) and '"M"' in c["unparsed"].replace("'", '"')
        cell = _latest_cell(cells, _pred)
        sb = _run_cell_sandbox(cell)
        if sb is None:
            return False, "請在 9-1-5 挑戰題建立 3x4 草地地圖，並將 (0,3)、(1,1)、(2,0) 改為 \"M\" 印出！"
        maps = [v for k, v in sb.items() if not k.startswith("_") and _is_2d_list(v, 3, 4, str)]
        if maps and sb["_lines"]:
            mp = maps[0]
            if mp[0][3] == "M" and mp[1][1] == "M" and mp[2][0] == "M":
                m_cnt = sum(1 for row in mp for ch in row if ch == "M")
                if m_cnt == 3:
                    return True, "打地鼠 3x4 地圖三處原地修改為 'M' 正確！"
            return False, "請確認只將 (0,3)、(1,1)、(2,0) 這三處原地修改為 \"M\"！"
        return False, "請確認地圖尺寸為 3x4 且有印出修改後地圖！"

    def _check_916_demo(g):
        obj = g.get("demo_mat")
        if _is_2d_list(obj, 3, 3, int):
            return True, "已執行 9-1-6 範例：負向索引精準定位！"
        if _latest_cell(cells, lambda c: "demo_mat" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-1-6 範例：負向索引精準定位！"
        return False, "請先點擊 9-1-6 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_916_fill(g):
        cell = _latest_cell(cells, lambda c: "lst_itm" in c["top_names"] and "scndlstfst" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if (
                sb is not None
                and sb.get("lst_itm") == 20
                and sb.get("scndlstfst") == 11
                and "[-1][-1]" in cell["clean"]
                and "[-2][0]" in cell["clean"]
            ):
                return True, "負向索引 lst_itm 與 scndlstfst 填空正確！"
            return False, "請在 9-1-6 填空題使用負向索引 grid_data[-1][-1] 與 grid_data[-2][0]！"
        if not cells and g.get("lst_itm") == 20 and g.get("scndlstfst") == 11:
            return True, "負向索引 lst_itm 與 scndlstfst 填空正確！"
        return False, "請在 9-1-6 填空題完成負向索引取值並執行！"

    def _check_916_prac(_g):
        cell = _latest_cell(cells, lambda c: "arr" in c["top_names"] and _has_print_stmt(c["tree"]))
        sb = _run_cell_sandbox(cell)
        if sb is None or not _is_2d_list(sb.get("arr"), elem_types=int):
            return False, "請在 9-1-6 練習題讀取 arr[-1][0] 與 arr[-1][-1] 並印出相加總和！"
        arr = sb["arr"]
        expected = arr[-1][0] + arr[-1][-1]
        if "[-1][0]" in cell["clean"] and "[-1][-1]" in cell["clean"] and str(expected) in sb["_stdout"]:
            return True, f"末列負向索引首末相加正確（{expected}）！"
        return False, f"請使用 arr[-1][0] 與 arr[-1][-1] 相加並印出結果（預期 {expected}）！"

    def _check_916_chal(_g):
        import copy

        def _extract_neg_sub_info(sub_node):
            """若 sub_node 形如 <Name>[-1][-1] 或 <Name>[-2][-2]，回傳 (name, idx_str)。"""
            if not isinstance(sub_node, ast.Subscript):
                return None
            if not isinstance(sub_node.value, ast.Subscript):
                return None
            base_node = sub_node.value.value
            if not isinstance(base_node, ast.Name):
                return None
            outer_txt = ast.unparse(sub_node.slice).replace(" ", "")
            inner_txt = ast.unparse(sub_node.value.slice).replace(" ", "")
            if inner_txt == "-1" and outer_txt == "-1":
                return (base_node.id, "-1")
            if inner_txt == "-2" and outer_txt == "-2":
                return (base_node.id, "-2")
            return None

        def _matched_arr_names(tree_obj):
            hits_m1 = set()
            hits_m2 = set()
            for node in ast.walk(tree_obj):
                if isinstance(node, ast.Assign):
                    for target_node in node.targets:
                        for sub_node in ast.walk(target_node):
                            info = _extract_neg_sub_info(sub_node)
                            if info is None:
                                continue
                            arr_nm, idx_tag = info
                            if idx_tag == "-1":
                                hits_m1.add(arr_nm)
                            else:
                                hits_m2.add(arr_nm)
            return sorted(hits_m1 & hits_m2)

        def _pred(c):
            if not (_has_sub_assign(c["tree"]) and _has_print_stmt(c["tree"])):
                return False
            return bool(_matched_arr_names(c["tree"]))

        cell = _latest_cell(cells, _pred)
        sb = _run_cell_sandbox(cell)
        if sb is None or not sb["_lines"]:
            return False, "請在 9-1-6 挑戰題以負向索引交換 [-1][-1] 與 [-2][-2] 並印出這兩列！"

        matched_arrs = _matched_arr_names(cell["tree"])
        candidate_arrs = [
            nm for nm in matched_arrs
            if _is_2d_list(sb.get(nm)) and len(sb[nm]) >= 2 and len(sb[nm][0]) >= 2
        ]
        if not candidate_arrs:
            return False, "請宣告至少 2x2 的二維陣列並交換 [-1][-1] 與 [-2][-2]！"

        sentinel_m1 = 73939133
        sentinel_m2 = 91827365
        for arr_nm in candidate_arrs:
            first_neg_idx = None
            for stmt_idx, stmt_node in enumerate(cell["tree"].body):
                found_here = False
                for sub_node in ast.walk(stmt_node):
                    info = _extract_neg_sub_info(sub_node)
                    if info is not None and info[0] == arr_nm:
                        found_here = True
                        break
                if found_here:
                    first_neg_idx = stmt_idx
                    break
            if first_neg_idx is None or first_neg_idx == 0:
                continue

            tree_copy = copy.deepcopy(cell["tree"])
            inj_m1 = ast.parse(f"{arr_nm}[-1][-1] = {sentinel_m1}").body[0]
            inj_m2 = ast.parse(f"{arr_nm}[-2][-2] = {sentinel_m2}").body[0]
            tree_copy.body.insert(first_neg_idx, inj_m2)
            tree_copy.body.insert(first_neg_idx, inj_m1)
            ast.fix_missing_locations(tree_copy)

            sb2 = _run_cell_sandbox({"tree": tree_copy})
            if sb2 is None:
                continue
            mat_after = sb2.get(arr_nm)
            out2 = sb2["_stdout"]
            if (
                _is_2d_list(mat_after)
                and len(mat_after) >= 2
                and len(mat_after[-1]) >= 2
                and len(mat_after[-2]) >= 2
                and mat_after[-1][-1] == sentinel_m2
                and mat_after[-2][-2] == sentinel_m1
                and str(sentinel_m2) in out2
                and str(sentinel_m1) in out2
            ):
                return True, "負向索引元素對調交換與輸出正確！"

        return False, "未偵測到兩格數值確實對調交換，請確認使用 tuple 交換或暫存變數交換 [-1][-1] 與 [-2][-2] 並印出結果！"

    # 題目檢驗清單：v2 新制 24 題（範例 25 + 填空 25 + 練習 25 + 挑戰 25 = 100）
    test_cases = [
        # 9-1-1 (5/5/5/5 = 20)
        ("9-1-1", "範例題", "執行範例：手動建立 2D 陣列 (demo_sc091)", 5, ("demo_sc091",), _check_911_demo),
        ("9-1-1", "填空題", "宣告 3x2 座位表 seating", 5, ("seating",), _check_911_fill),
        ("9-1-1", "練習題", "手動宣告 2x3 整數陣列 grid 並印出兩列", 5, ("grid",), _check_911_prac),
        ("9-1-1", "挑戰題", "2x4 巴士座位分佈 bus_seats", 5, ("bus_seats",), _check_911_chal),

        # 9-1-2 (4/4/4/4 = 16)
        ("9-1-2", "範例題", "執行範例：量測不同矩陣尺寸 (demo_tbl)", 4, ("demo_tbl",), _check_912_demo),
        ("9-1-2", "填空題", "長度函式計算 R091, C091 與 tot_clls", 4, ("R091", "C091", "tot_clls"), _check_912_fill),
        ("9-1-2", "練習題", "計算 matrix 維度 R4, C4 與格式化輸出", 4, ("matrix", "R4", "C4"), _check_912_prac),
        ("9-1-2", "挑戰題", "棋盤方陣判定 (R == C)", 4, (), _check_912_chal),

        # 9-1-3 (4/4/4/4 = 16)
        ("9-1-3", "範例題", "執行範例：整列提取與一維複用 (demo_sc9)", 4, ("demo_sc9",), _check_913_demo),
        ("9-1-3", "填空題", "整列提取 row_1 與單格 student", 4, ("row_1", "student"), _check_913_fill),
        ("9-1-3", "練習題", "成績矩陣第 0 列總和與 grades[2][1] 提取", 4, ("grades",), _check_913_prac),
        ("9-1-3", "挑戰題", "水果清單第 1 列長度與成員檢查 items", 4, ("items",), _check_913_chal),

        # 9-1-4 (4/4/4/4 = 16)
        ("9-1-4", "範例題", "執行範例：九宮格精準打靶定位 (demo_grid)", 4, ("demo_grid",), _check_914_demo),
        ("9-1-4", "填空題", "井字棋盤四個角落 corners", 4, ("corners",), _check_914_fill),
        ("9-1-4", "練習題", "數值矩陣四角加總 corner_sum", 4, ("matrix_data", "corner_sum"), _check_914_prac),
        ("9-1-4", "挑戰題", "十字中心五格數值總和", 4, (), _check_914_chal),

        # 9-1-5 (4/4/4/4 = 16)
        ("9-1-5", "範例題", "執行範例：原地修改網格內容 (demo_brd)", 4, ("demo_brd",), _check_915_demo),
        ("9-1-5", "填空題", "庫存網格修改 invn[0][1] = 50", 4, ("invn",), _check_915_fill),
        ("9-1-5", "練習題", "3x3 全 0 陣列 gd 三處原地修改", 4, ("gd",), _check_915_prac),
        ("9-1-5", "挑戰題", "打地鼠地圖三處冒頭原地替換為 'M'", 4, (), _check_915_chal),

        # 9-1-6 (4/4/4/4 = 16)
        ("9-1-6", "範例題", "執行範例：負向索引定位 (demo_mat)", 4, ("demo_mat",), _check_916_demo),
        ("9-1-6", "填空題", "負向索引存取 lst_itm 與 scndlstfst", 4, ("lst_itm", "scndlstfst"), _check_916_fill),
        ("9-1-6", "練習題", "末列首項與末項相加總和 arr", 4, ("arr",), _check_916_prac),
        ("9-1-6", "挑戰題", "負向索引元素對調交換 values", 4, ("values",), _check_916_chal),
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
    print(" 📊 《PythAPCS123》單元 9-1：二維陣列概念與座標元素存取 —— 自動評分報告")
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

    log_data = {
        "unit": "9-1",
        "unit_title": "二維陣列概念與座標元素存取",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_9_1.py",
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
auto_grade_unit_9_1()

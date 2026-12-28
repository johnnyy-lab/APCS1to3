# ==============================================================================
# 🧪 《PythAPCS123》單元 9-2：二維陣列動態輸入讀取與解包輸出 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_9_2.py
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
NOTEBOOK_FILE = "PythAPCS123_9-2_2d_array_dynamic_input_and_unpacking_output.ipynb"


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


def auto_grade_unit_9_2(env=None):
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

    def _run_cell_sandbox(cell):
        if cell is None:
            return None
        lines = []

        def _fake_print(*args, sep=" ", end="\n", **_kwargs):
            lines.append(sep.join(str(a) for a in args) + end)

        sandbox = {"__name__": "__grader_sandbox__", "print": _fake_print}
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

    def _has_attr_call(tree, attr):
        return any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == attr
            for node in ast.walk(tree)
        )

    def _has_print_starred(tree, require_sep=False):
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print":
                if any(isinstance(a, ast.Starred) for a in node.args):
                    if not require_sep or any(kw.arg == "sep" for kw in node.keywords):
                        return True
        return False

    def _has_nested_listcomp(tree):
        for node in ast.walk(tree):
            if isinstance(node, ast.ListComp):
                if any(isinstance(sub, ast.ListComp) for sub in ast.walk(node.elt)):
                    return True
        return False

    def _has_for(tree):
        return any(isinstance(node, ast.For) for node in ast.walk(tree))

    def _check_921_demo(g):
        if g.get("demo_fstln") == "3 4":
            return True, "已執行 9-2-1 範例：拆解多行輸入的尺寸規格！"
        if _latest_cell(cells, lambda c: "demo_fstln" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-2-1 範例：拆解多行輸入的尺寸規格！"
        return False, "請先點擊 9-2-1 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_921_fill(g):
        cell = _latest_cell(cells, lambda c: "hdr_inpt" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("R") == 5 and sb.get("C") == 8 and _has_attr_call(cell["tree"], "split"):
                return True, "hdr_inpt.split() 解包 R=5, C=8 填空正確！"
            return False, "請在 9-2-1 填空題補齊 hdr_inpt.split() 並執行！"
        if not cells and g.get("hdr_inpt") == "5 8":
            return True, "hdr_inpt.split() 解包 R=5, C=8 填空正確！"
        return False, "請在 9-2-1 填空題填入 split 並點擊播放鍵執行！"

    def _check_921_prac(_g):
        cell = _latest_cell(cells, lambda c: "dim_str" in c["top_names"] and _has_call(c["tree"], "print"))
        sb = _run_cell_sandbox(cell)
        if sb is None or not isinstance(sb.get("dim_str"), str):
            return False, "請在 9-2-1 練習題讀取 dim_str 中的 R 與 C，並印出「預計讀取 R 橫列，每列 C 個數值」！"
        try:
            r, c = map(int, sb["dim_str"].split())
        except Exception:
            return False, "dim_str 格式應為兩個以空白分隔的整數（例如 \"2 3\"）！"
        out = sb["_stdout"].replace(",", "，")
        if f"預計讀取 {r} 橫列，每列 {c} 個數值" in out:
            return True, f"尺寸讀取與格式化輸出正確（{r} 橫列，每列 {c} 個數值）！"
        return False, f"請確認輸出包含「預計讀取 {r} 橫列，每列 {c} 個數值」！"

    def _check_921_chal(_g):
        cell = _latest_cell(cells, lambda c: "sizes" in c["top_names"] and _has_call(c["tree"], "print"))
        sb = _run_cell_sandbox(cell)
        if sb is None or not isinstance(sb.get("sizes"), str):
            return False, "請在 9-2-1 挑戰題讀入 sizes 並判斷是否為方陣，輸出「方陣: True」或「方陣: False」！"
        try:
            r, c = map(int, sb["sizes"].split())
        except Exception:
            return False, "sizes 格式應為兩個整數（例如 \"4 4\"）！"
        has_eq = any(isinstance(op, ast.Eq) for node in ast.walk(cell["tree"]) if isinstance(node, ast.Compare) for op in node.ops)
        expected = f"方陣: {r == c}"
        if has_eq and expected in sb["_stdout"]:
            return True, f"方陣判定輸出正確（{expected}）！"
        return False, f"請使用 == 比較列數與行數，並輸出「{expected}」！"

    def _check_922_demo(g):
        if g.get("demo_gd") == [[10, 20, 30], [40, 50, 60], [70, 80, 90]]:
            return True, "已執行 9-2-2 範例：使用 append 逐步拼裝二維陣列！"
        if _latest_cell(cells, lambda c: "demo_gd" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-2-2 範例：使用 append 逐步拼裝二維陣列！"
        return False, "請先點擊 9-2-2 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_922_fill(g):
        expected = [[1, 2, 3, 4], [5, 6, 7, 8]]
        cell = _latest_cell(cells, lambda c: "gd092" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if (
                sb is not None
                and sb.get("gd092") == expected
                and _has_attr_call(cell["tree"], "split")
                and _has_attr_call(cell["tree"], "append")
            ):
                return True, "逐列 split() 與 append() 拼裝 gd092 填空正確！"
            return False, "請在 9-2-2 填空題補齊 split 與 append 並執行！"
        if not cells and g.get("gd092") == expected:
            return True, "逐列 split() 與 append() 拼裝 gd092 填空正確！"
        return False, "請在 9-2-2 填空題完成 gd092 拼裝並執行！"

    def _check_922_prac(_g):
        cell = _latest_cell(cells, lambda c: "inpt_lns" in c["top_names"] and "gd2" in c["top_names"])
        sb = _run_cell_sandbox(cell)
        if sb is None or not isinstance(sb.get("inpt_lns"), list):
            return False, "請在 9-2-2 練習題用迴圈與 .append() 將 inpt_lns 拼裝為 gd2 並印出各列！"
        try:
            expected = [[int(t) for t in ln.split()] for ln in sb["inpt_lns"]]
        except Exception:
            return False, "inpt_lns 每行應為空白分隔的整數字串！"
        if (
            sb.get("gd2") == expected
            and _has_for(cell["tree"])
            and _has_attr_call(cell["tree"], "append")
            and all(str(row) in sb["_stdout"] for row in expected)
        ):
            return True, "gd2 逐列 append 拼裝與輸出完全正確！"
        return False, "請確認使用 for 迴圈搭配 .append() 建立 gd2，並印出每一列！"

    def _check_922_chal(_g):
        cell = _latest_cell(
            cells,
            lambda c: _has_for(c["tree"]) and _has_attr_call(c["tree"], "append") and _has_call(c["tree"], "print") and "30 40 50" in c["src"],
        )
        if cell is None:
            cell = _latest_cell(
                cells,
                lambda c: "lines" in c["top_names"] and "gd092" not in c["top_names"] and _has_attr_call(c["tree"], "append") and _has_call(c["tree"], "print"),
            )
        sb = _run_cell_sandbox(cell)
        if sb is None or not isinstance(sb.get("lines"), list):
            return False, "請在 9-2-2 挑戰題讀入 lines 並於每次 append 後印出該列總和！"
        try:
            sums = [sum(int(t) for t in ln.split()) for ln in sb["lines"]]
        except Exception:
            return False, "lines 應包含數值字串清單！"
        out = sb["_stdout"]
        if all(str(sv) in out for sv in sums):
            return True, "逐列 append 與各列總和輸出正確！"
        return False, f"請在每次 append 後印出當前列總和（預期包含 {sums}）！"

    def _check_923_demo(g):
        if g.get("demo_gd092") == [[1, 2, 3], [4, 5, 6], [7, 8, 9]]:
            return True, "已執行 9-2-3 範例：巢狀列表生成式一行讀取！"
        if _latest_cell(cells, lambda c: "demo_gd092" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-2-3 範例：巢狀列表生成式一行讀取！"
        return False, "請先點擊 9-2-3 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_923_fill(g):
        expected = [[10, 20], [30, 40]]
        cell = _latest_cell(cells, lambda c: "gd3" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("gd3") == expected and _has_nested_listcomp(cell["tree"]):
                return True, "巢狀列表生成式讀取 gd3 填空正確！"
            return False, "請在 9-2-3 填空題填入 R6 完成雙層列表生成式！"
        if not cells and g.get("gd3") == expected:
            return True, "巢狀列表生成式讀取 gd3 填空正確！"
        return False, "請在 9-2-3 填空題完成 gd3 讀取並執行！"

    def _check_923_prac(_g):
        cell = _latest_cell(cells, lambda c: "mock_data" in c["top_names"] and _has_call(c["tree"], "print"))
        sb = _run_cell_sandbox(cell)
        if sb is None or not _has_nested_listcomp(cell["tree"]):
            return False, "請在 9-2-3 練習題使用巢狀列表生成式讀取 mock_data 並印出兩列！"
        mats = [v for k, v in sb.items() if not k.startswith("_") and isinstance(v, list) and v and all(isinstance(r, list) and r and all(isinstance(e, int) for e in r) for r in v)]
        if mats and all(str(row) in sb["_stdout"] for row in mats[0]):
            return True, "巢狀列表生成式讀取 mock_data 與輸出完全正確！"
        return False, "請確認使用巢狀列表生成式讀取並印出每一列！"

    def _check_923_chal(_g):
        cell = _latest_cell(
            cells,
            lambda c: _has_nested_listcomp(c["tree"]) and _has_call(c["tree"], "print") and "1 2" in c["src"] and "5 6" in c["src"],
        )
        sb = _run_cell_sandbox(cell)
        if sb is None:
            return False, "請在 9-2-3 挑戰題用巢狀列表生成式讀取並印出各列總和串列 [3, 7, 11]！"
        if "[3, 7, 11]" in sb["_stdout"]:
            return True, "巢狀列表生成式與各列總和 [3, 7, 11] 計算正確！"
        return False, "請計算每一列總和並印出串列 [3, 7, 11]！"

    def _check_924_demo(g):
        obj = g.get("demo_m092")
        if isinstance(obj, list) and len(obj) == 3:
            return True, "已執行 9-2-4 範例：標準逐列解包輸出對比！"
        if _latest_cell(cells, lambda c: "demo_m092" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-2-4 範例：標準逐列解包輸出對比！"
        return False, "請先點擊 9-2-4 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_924_fill(_g):
        cell = _latest_cell(cells, lambda c: "brd" in c["top_names"])
        sb = _run_cell_sandbox(cell)
        if sb is None or not _has_print_starred(cell["tree"]):
            return False, "請在 9-2-4 填空題填入星號 * 成為 print(*row)！"
        expected_lines = ["X O X", "O X O", "X X O"]
        if [ln.strip() for ln in sb["_lines"]] == expected_lines:
            return True, "print(*row) 解包輸出填空正確！"
        return False, "請確認使用 print(*row) 輸出三列棋盤：X O X / O X O / X X O！"

    def _check_924_prac(_g):
        cell = _latest_cell(cells, lambda c: "ans_grid" in c["top_names"] and _has_print_starred(c["tree"]))
        sb = _run_cell_sandbox(cell)
        if sb is None or not isinstance(sb.get("ans_grid"), list):
            return False, "請在 9-2-4 練習題使用 for 迴圈搭配 print(*row) 解包印出 ans_grid！"
        expected_lines = [" ".join(str(v) for v in row) for row in sb["ans_grid"]]
        if [ln.strip() for ln in sb["_lines"]] == expected_lines:
            return True, "ans_grid 逐列解包輸出完全正確！"
        return False, "請使用 for row in ans_grid: print(*row) 逐列解包輸出！"

    def _check_924_chal(_g):
        cell = _latest_cell(cells, lambda c: "grid92" in c["top_names"] and _has_print_starred(c["tree"], require_sep=True))
        sb = _run_cell_sandbox(cell)
        if sb is None:
            return False, "請在 9-2-4 挑戰題使用 print(*row, sep=\" - \") 輸出 grid92！"
        if "1 - 2 - 3" in sb["_stdout"] and "4 - 5 - 6" in sb["_stdout"]:
            return True, "自訂分隔符解包輸出（sep=\" - \"）正確！"
        return False, "請確認輸出包含 \"1 - 2 - 3\" 與 \"4 - 5 - 6\"！"

    def _check_925_demo(g):
        obj = g.get("demo_ugd")
        if isinstance(obj, list) and len(obj) == 3:
            return True, "已執行 9-2-5 範例：參差不齊 vs 工整排版對照！"
        if _latest_cell(cells, lambda c: "demo_ugd" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-2-5 範例：參差不齊 vs 工整排版對照！"
        return False, "請先點擊 9-2-5 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_925_fill(_g):
        cell = _latest_cell(cells, lambda c: "ns092" in c["top_names"])
        sb = _run_cell_sandbox(cell)
        if sb is None or ":3d" not in cell["src"]:
            return False, "請在 9-2-5 填空題填入 :3d 與空白換行 print()！"
        if sb["_lines"] == ["  1 25  3", " 40  5 60"]:
            return True, "f-string :3d 固定寬度排版填空正確！"
        return False, "請確認使用 :3d 寬度與 print() 換行，輸出兩列對齊數字！"

    def _check_925_prac(_g):
        cell = _latest_cell(cells, lambda c: "gd5" in c["top_names"] and _has_call(c["tree"], "print"))
        sb = _run_cell_sandbox(cell)
        if sb is None or not isinstance(sb.get("gd5"), list) or ":5d" not in cell["src"]:
            return False, "請在 9-2-5 練習題使用雙重迴圈搭配 f\"{fmt_num:5d}\" 工整印出 gd5！"
        expected_lines = ["".join(f"{v:5d}" for v in row) for row in sb["gd5"]]
        if sb["_lines"] == expected_lines:
            return True, "雙重迴圈 :5d 工整排版輸出完全正確！"
        return False, "請確認每格以 5 格寬度（:5d）不換行輸出，每列結束換行！"

    def _check_925_chal(_g):
        def _pred(c):
            return _has_call(c["tree"], "print") and any(fmt in c["src"] for fmt in (":2d", ":3d", ":4d")) and "gd5" not in c["top_names"] and "ns092" not in c["top_names"]
        cell = _latest_cell(cells, _pred)
        sb = _run_cell_sandbox(cell)
        if sb is None or len(sb["_lines"]) < 3:
            return False, "請在 9-2-5 挑戰題用雙重迴圈以 :3d 排版印出 3x3 乘法表！"
        rows = [[int(t) for t in ln.split()] for ln in sb["_lines"][:3] if ln.split()]
        if rows == [[1, 2, 3], [2, 4, 6], [3, 6, 9]]:
            return True, "3x3 乘法表固定寬度排版輸出正確！"
        return False, "請確認印出 3 列乘法表：[1, 2, 3]、[2, 4, 6]、[3, 6, 9]！"

    def _check_926_demo(g):
        obj = g.get("demo_maze")
        if isinstance(obj, list) and obj and obj[0][0] == "*":
            return True, "已執行 9-2-6 範例：字元地圖讀取與原地修改！"
        if _latest_cell(cells, lambda c: "demo_maze" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-2-6 範例：字元地圖讀取與原地修改！"
        return False, "請先點擊 9-2-6 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_926_fill(g):
        expected = [["A", "B", "C"], ["D", "E", "F"]]
        cell = _latest_cell(cells, lambda c: "char_grid" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("char_grid") == expected and _has_call(cell["tree"], "list"):
                return True, "list() 拆解字元地圖 char_grid 填空正確！"
            return False, "請在 9-2-6 填空題填入 list 將每行字串拆解為字元串列！"
        if not cells and g.get("char_grid") == expected:
            return True, "list() 拆解字元地圖 char_grid 填空正確！"
        return False, "請在 9-2-6 填空題完成 char_grid 建立並執行！"

    def _check_926_prac(_g):
        cell = _latest_cell(cells, lambda c: "mock_maze" in c["top_names"] and _has_call(c["tree"], "print"))
        sb = _run_cell_sandbox(cell)
        if sb is None or not _has_attr_call(cell["tree"], "join"):
            return False, "請在 9-2-6 練習題讀取 mock_maze 為字元網格、原地修改為 \"X\" 並以 \"\".join(row) 印出！"
        lines = [ln.strip() for ln in sb["_lines"]]
        if lines == ["..#", "#X.", "..."] or lines == ["OX", "OO"]:
            return True, "字元網格讀入、原地修改為 'X' 與 join 輸出完全正確！"
        return False, "請確認原地修改指定座標為 \"X\" 並用 \"\".join(row) 逐列印出！"

    def _check_926_chal(_g):
        def _pred(c):
            return _has_call(c["tree"], "print") and "*..*" in c["src"] and ".**." in c["src"]
        cell = _latest_cell(cells, _pred)
        sb = _run_cell_sandbox(cell)
        if sb is None:
            return False, "請在 9-2-6 挑戰題讀入字元地圖並統計星號 \"*\" 的總數印出！"
        has_logic = _has_for(cell["tree"]) or _has_attr_call(cell["tree"], "count") or _has_call(cell["tree"], "sum")
        if has_logic and "6" in sb["_stdout"]:
            return True, "字元地圖星號 '*' 總數統計正確（6 顆）！"
        return False, "請使用迴圈或 count 統計地圖中 \"*\" 總數（預期為 6）並印出！"

    # 題目檢驗清單：v2 新制 24 題（範例 25 + 填空 25 + 練習 25 + 挑戰 25 = 100）
    test_cases = [
        # 9-2-1 (5/5/5/5 = 20)
        ("9-2-1", "範例題", "執行範例：拆解尺寸規格 (demo_fstln)", 5, ("demo_fstln",), _check_921_demo),
        ("9-2-1", "填空題", "hdr_inpt.split() 解包 R 與 C", 5, ("hdr_inpt",), _check_921_fill),
        ("9-2-1", "練習題", "解析 dim_str 並格式化輸出列與行", 5, ("dim_str",), _check_921_prac),
        ("9-2-1", "挑戰題", "解析 sizes 判定是否為方陣", 5, ("sizes",), _check_921_chal),

        # 9-2-2 (4/4/4/4 = 16)
        ("9-2-2", "範例題", "執行範例：append 拼裝二維陣列 (demo_gd)", 4, ("demo_gd",), _check_922_demo),
        ("9-2-2", "填空題", "補齊 split 與 append 拼裝 gd092", 4, ("gd092",), _check_922_fill),
        ("9-2-2", "練習題", "迴圈 append 將 inpt_lns 轉為 gd2", 4, ("inpt_lns", "gd2"), _check_922_prac),
        ("9-2-2", "挑戰題", "逐列 append 並印出各列總和", 4, (), _check_922_chal),

        # 9-2-3 (4/4/4/4 = 16)
        ("9-2-3", "範例題", "執行範例：巢狀列表生成式讀取 (demo_gd092)", 4, ("demo_gd092",), _check_923_demo),
        ("9-2-3", "填空題", "巢狀列表生成式讀取 gd3", 4, ("gd3",), _check_923_fill),
        ("9-2-3", "練習題", "巢狀生成式讀取 mock_data 並印出兩列", 4, ("mock_data",), _check_923_prac),
        ("9-2-3", "挑戰題", "巢狀生成式讀取並印出各列總和串列", 4, (), _check_923_chal),

        # 9-2-4 (4/4/4/4 = 16)
        ("9-2-4", "範例題", "執行範例：解包輸出對比 (demo_m092)", 4, ("demo_m092",), _check_924_demo),
        ("9-2-4", "填空題", "解包輸出 brd（print(*row)）", 4, ("brd",), _check_924_fill),
        ("9-2-4", "練習題", "迴圈解包輸出 ans_grid", 4, ("ans_grid",), _check_924_prac),
        ("9-2-4", "挑戰題", "自訂分隔符解包輸出 grid92", 4, ("grid92",), _check_924_chal),

        # 9-2-5 (4/4/4/4 = 16)
        ("9-2-5", "範例題", "執行範例：固定寬度對齊對照 (demo_ugd)", 4, ("demo_ugd",), _check_925_demo),
        ("9-2-5", "填空題", "f-string :3d 寬度排版輸出 ns092", 4, ("ns092",), _check_925_fill),
        ("9-2-5", "練習題", "雙重迴圈 :5d 工整排版印出 gd5", 4, ("gd5",), _check_925_prac),
        ("9-2-5", "挑戰題", "3x3 乘法表固定寬度排版輸出", 4, (), _check_925_chal),

        # 9-2-6 (4/4/4/4 = 16)
        ("9-2-6", "範例題", "執行範例：字元地圖讀取與修改 (demo_maze)", 4, ("demo_maze",), _check_926_demo),
        ("9-2-6", "填空題", "list() 拆解字元地圖 char_grid", 4, ("char_grid",), _check_926_fill),
        ("9-2-6", "練習題", "讀入 mock_maze 並原地修改為 'X'", 4, ("mock_maze",), _check_926_prac),
        ("9-2-6", "挑戰題", "統計字元地圖中 '*' 星號總數", 4, (), _check_926_chal),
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
    print(" 📊 《PythAPCS123》單元 9-2：二維陣列動態輸入讀取與解包輸出 —— 自動評分報告")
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
        "unit": "9-2",
        "unit_title": "二維陣列動態輸入讀取與解包輸出",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_9_2.py",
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
auto_grade_unit_9_2()

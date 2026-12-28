# ==============================================================================
# 🧪 《PythAPCS123》單元 9-4：二維網格雙重走訪與行列統計 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_9_4.py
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
NOTEBOOK_FILE = "PythAPCS123_9-4_2d_array_traversal_and_row_col_statistics.ipynb"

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


def auto_grade_unit_9_4(env=None):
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

    def _count_for(tree):
        return sum(1 for node in ast.walk(tree) if isinstance(node, ast.For))

    def _has_node(tree, node_types):
        return any(isinstance(node, node_types) for node in ast.walk(tree))

    def _is_2d(obj, elem_types=None):
        if not isinstance(obj, list) or len(obj) < 1:
            return False
        for row in obj:
            if not isinstance(row, list) or len(row) < 1:
                return False
            if elem_types is not None:
                for it in row:
                    if not isinstance(it, elem_types) or isinstance(it, bool):
                        return False
        return True

    def _first_2d_int(sb):
        for k, v in sb.items():
            if not k.startswith("_") and _is_2d(v, (int, float)):
                return v
        return None

    # 9-4-1
    def _check_941_demo(g):
        if g.get("demo_gd094") == [[10, 20, 30], [40, 50, 60]]:
            return True, "已執行 9-4-1 範例：雙重迴圈座標軌跡視覺化！"
        if _latest_cell(cells, lambda c: "demo_gd094" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-4-1 範例：雙重迴圈座標軌跡視覺化！"
        return False, "請先點擊 9-4-1 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_941_fill(_g):
        excluded = {"mat094", "symbols", "sales", "matrix_data", "scores", "mat1", "table", "mat2", "matrix_grid", "depth", "gd094", "sc094", "gd11"}
        def _pred(c):
            return (
                "R" in c["top_names"]
                and "C" in c["top_names"]
                and _count_for(c["tree"]) >= 2
                and _has_call(c["tree"], "print")
                and not (c["top_names"] & excluded)
            )
        cell = _latest_cell(cells, _pred)
        sb = _run_cell_sandbox(cell)
        if sb is None or len(sb["_lines"]) < 3:
            return False, "請在 9-4-1 填空題補齊 range(R) 與 range(C) 印出 3x2 座標對！"
        lns = sb["_lines"]
        ok = (
            "(0, 0)" in lns[0] and "(0, 1)" in lns[0]
            and "(1, 0)" in lns[1] and "(1, 1)" in lns[1]
            and "(2, 0)" in lns[2] and "(2, 1)" in lns[2]
        )
        if ok:
            return True, "雙重迴圈 range(R) 與 range(C) 座標生成填空正確！"
        return False, "請確認輸出依序包含 (0, 0) (0, 1)、(1, 0) (1, 1)、(2, 0) (2, 1)！"

    def _check_941_prac(_g):
        cell = _latest_cell(cells, lambda c: "mat094" in c["top_names"] and _count_for(c["tree"]) >= 2 and _has_call(c["tree"], "print"))
        sb = _run_cell_sandbox(cell)
        if sb is None or not _is_2d(sb.get("mat094"), int):
            return False, "請在 9-4-1 練習題用雙重迴圈走訪 mat094 並在同一行印出所有數值！"
        m = sb["mat094"]
        expected = [str(x) for row in m for x in row]
        if sb["_stdout"].split() == expected and len(sb["_lines"]) == 1:
            return True, "mat094 雙重迴圈走訪與同行輸出完全正確！"
        return False, f"請確認輸出在同一行以空白隔開：{' '.join(expected)}"

    def _check_941_chal(_g):
        def _pred(c):
            has_sym = "symbols" in c["top_names"] or '[["A","B"],["C","D"],["E","F"]]' in c["clean"].replace("'", '"')
            return has_sym and _count_for(c["tree"]) >= 2 and _has_node(c["tree"], ast.If) and _has_call(c["tree"], "print")
        cell = _latest_cell(cells, _pred)
        sb = _run_cell_sandbox(cell)
        if sb is None or not sb["_lines"]:
            return False, "請在 9-4-1 挑戰題使用雙重迴圈與 if 條件只印出第 1 列 (r == 1) 的字元！"
        sym = sb.get("symbols")
        if not _is_2d(sym, str):
            sym = next((v for k, v in sb.items() if not k.startswith("_") and _is_2d(v, str) and len(v) >= 2), None)
        if sym is None or len(sym) < 2:
            return False, "請宣告至少 2 列的字串二維陣列 symbols 並只印出第 1 列！"
        out = sb["_stdout"]
        row1 = sym[1]
        others = [ch for r_i, row in enumerate(sym) if r_i != 1 for ch in row]
        tokens = set(out.split())
        if all(ch in out for ch in row1) and not any(ch in tokens for ch in others if ch not in row1) and not any(ch in out for ch in others if len(ch) == 1 and ch not in row1):
            return True, "雙重迴圈條件過濾第 1 列字元輸出正確！"
        return False, "請確認只印出第 1 列（例如 C、D），不可印出其他列字元！"

    # 9-4-2
    def _check_942_demo(g):
        if g.get("demo_rsms") == [255, 285, 195]:
            return True, "已執行 9-4-2 範例：學生成績單橫列直接統計！"
        if _latest_cell(cells, lambda c: "demo_rsms" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-4-2 範例：學生成績單橫列直接統計！"
        return False, "請先點擊 9-4-2 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_942_fill(g):
        cell = _latest_cell(cells, lambda c: "sales" in c["top_names"] and ("total" in c["unparsed"] or _has_call(c["tree"], "sum")))
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and _has_call(cell["tree"], "sum") and sb.get("total") == 1500 and "600" in sb["_stdout"] and "1500" in sb["_stdout"]:
                return True, "直接走訪每一列並使用 sum(row) 填空正確！"
            return False, "請在 9-4-2 填空題填入 sum 計算 total = sum(row)！"
        if not cells and g.get("sales") == [[100, 200, 300], [400, 500, 600]] and g.get("total") == 1500:
            return True, "直接走訪每一列並使用 sum(row) 填空正確！"
        return False, "請在 9-4-2 填空題完成 sum(row) 並執行！"

    def _check_942_prac(_g):
        cell = _latest_cell(cells, lambda c: "matrix_data" in c["top_names"] and _has_node(c["tree"], ast.For) and _has_call(c["tree"], "print"))
        sb = _run_cell_sandbox(cell)
        if sb is None or not _is_2d(sb.get("matrix_data"), (int, float)):
            return False, "請在 9-4-2 練習題直接走訪 matrix_data 每一列並印出 max(row) - min(row)！"
        md = sb["matrix_data"]
        expected = [str(max(row) - min(row)) for row in md]
        lns = sb["_lines"]
        if len(lns) >= len(expected) and all(exp in lns[i] for i, exp in enumerate(expected)):
            return True, "每一列全距（max - min）計算與輸出完全正確！"
        return False, f"請確認各列依序印出全距：{', '.join(expected)}"

    def _check_942_chal(_g):
        def _pred(c):
            return "scores" in c["top_names"] and "sc094" not in c["top_names"] and _has_call(c["tree"], "print")
        cell = _latest_cell(cells, _pred)
        sb = _run_cell_sandbox(cell)
        if sb is None or not _is_2d(sb.get("scores"), (int, float)):
            return False, "請在 9-4-2 挑戰題找出 scores 中哪一橫列的總和最大並印出該總和！"
        if not (_has_call(cell["tree"], "sum") or _count_for(cell["tree"]) >= 2):
            return False, "請透過 sum(row) 或雙重迴圈計算各列總和（勿直接寫死答案）！"
        expected = str(max(sum(row) for row in sb["scores"]))
        if expected in sb["_stdout"]:
            return True, f"最大列總和計算與輸出正確（{expected}）！"
        return False, f"請確認印出最大列總和（預期 {expected}）！"

    # 9-4-3
    def _check_943_demo(g):
        if _is_2d(g.get("demo_sc11"), int) and len(g.get("demo_sc11")) == 3:
            return True, "已執行 9-4-3 範例：帶編號橫列統計報表！"
        if _latest_cell(cells, lambda c: "demo_sc11" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-4-3 範例：帶編號橫列統計報表！"
        return False, "請先點擊 9-4-3 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_943_fill(g):
        cell = _latest_cell(cells, lambda c: "mat1" in c["top_names"] and "R11" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            out = sb["_stdout"] if sb else ""
            if (
                sb is not None
                and sb.get("R11") == 3
                and sb.get("highest") == 90
                and "第 0 列最高分: 45" in out
                and "第 1 列最高分: 89" in out
                and "第 2 列最高分: 90" in out
            ):
                return True, "帶編號橫列索引走訪填空正確！"
            return False, "請在 9-4-3 填空題填入 R11 與 r（range(R11) 與 mat1[r]）！"
        if not cells and g.get("R11") == 3 and g.get("highest") == 90:
            return True, "帶編號橫列索引走訪填空正確！"
        return False, "請在 9-4-3 填空題完成填空並執行！"

    def _check_943_prac(_g):
        cell = _latest_cell(cells, lambda c: "table" in c["top_names"] and _has_call(c["tree"], "print"))
        sb = _run_cell_sandbox(cell)
        if sb is None or not _is_2d(sb.get("table"), (int, float)):
            return False, "請在 9-4-3 練習題走訪 table，若列總和 >= 100 則印出「列 r 達標: 總和值」！"
        if not _has_node(cell["tree"], ast.Compare):
            return False, "請使用條件判斷（>= 100）篩選達標列！"
        tbl = sb["table"]
        out = sb["_stdout"]
        for r_i, row in enumerate(tbl):
            s = sum(row)
            tag = f"列 {r_i} 達標"
            if s >= 100:
                if tag not in out or str(s) not in out:
                    return False, f"第 {r_i} 列總和為 {s}（達標），請確認輸出包含「列 {r_i} 達標: {s}」！"
            else:
                if tag in out:
                    return False, f"第 {r_i} 列總和為 {s}（未達標），不應印出「{tag}」！"
        return True, "列總和條件篩選與達標通報完全正確！"

    def _has_even_step(tree):
        if _has_node(tree, ast.Mod):
            return True
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "range" and len(n.args) == 3:
                if isinstance(n.args[2], ast.Constant) and n.args[2].value == 2:
                    return True
        return False

    def _extract_ints(text):
        import re
        return set(re.findall(r"-?\d+", text))

    def _check_943_chal(_g):
        excluded = {"mat094", "symbols", "sales", "matrix_data", "scores", "mat1", "table", "mat2", "matrix_grid", "depth", "gd094", "sc094", "gd11"}
        def _pred(c):
            return (
                not (c["top_names"] & excluded)
                and _has_node(c["tree"], ast.For)
                and _has_call(c["tree"], "print")
                and _has_even_step(c["tree"])
            )
        cell = _latest_cell(cells, _pred)
        sb = _run_cell_sandbox(cell)
        if sb is None or not sb["_lines"]:
            return False, "請在 9-4-3 挑戰題走訪二維陣列，只印出偶數列（r % 2 == 0）的列總和！"
        m = _first_2d_int(sb)
        if not _is_2d(m, (int, float)) or len(m) < 2:
            return False, "請宣告至少 2 列的二維數值陣列並計算偶數列總和！"
        even_sums = [sum(m[r]) for r in range(0, len(m), 2)]
        odd_sums = [sum(m[r]) for r in range(1, len(m), 2)]
        out = sb["_stdout"]
        tokens = set(out.replace(",", " ").replace(":", " ").split())
        ok_each = all(str(v) in tokens for v in even_sums) and not any(str(v) in tokens for v in odd_sums if v not in even_sums)
        total_even = sum(even_sums)
        total_all = total_even + sum(odd_sums)
        ok_sum = str(total_even) in tokens and (sum(odd_sums) == 0 or str(total_all) not in tokens)
        if ok_each or ok_sum:
            return True, "偶數列索引篩選與總和計算正確！"
        return False, "請確認只輸出偶數列（r = 0, 2, ...）的總和，略過奇數列！"

    # 9-4-4
    def _check_944_demo(g):
        if g.get("demo_ssms") == [255, 270, 225]:
            return True, "已執行 9-4-4 範例：直行固定縱向累加統計！"
        if _latest_cell(cells, lambda c: "demo_ssms" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-4-4 範例：直行固定縱向累加統計！"
        return False, "請先點擊 9-4-4 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_944_fill(g):
        cell = _latest_cell(cells, lambda c: "mat2" in c["top_names"] and "col_sum" in c["unparsed"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            out = sb["_stdout"] if sb else ""
            if (
                sb is not None
                and sb.get("col_sum") == 9
                and "第 0 直行加總: 5" in out
                and "第 1 直行加總: 7" in out
                and "第 2 直行加總: 9" in out
            ):
                return True, "縱向直行走訪與累加填空正確！"
            return False, "請在 9-4-4 填空題補齊 C6、R13 與 c！"
        if not cells and g.get("col_sum") == 9 and g.get("R13") == 2 and g.get("C6") == 3:
            return True, "縱向直行走訪與累加填空正確！"
        return False, "請在 9-4-4 填空題完成填空並執行！"

    def _check_944_prac(_g):
        excluded = {"mat094", "symbols", "sales", "matrix_data", "scores", "mat1", "table", "mat2", "matrix_grid", "depth", "gd094", "sc094", "gd11"}
        def _pred(c):
            return (
                not (c["top_names"] & excluded)
                and "grid" in c["top_names"]
                and not _has_even_step(c["tree"])
                and _has_call(c["tree"], "print")
                and (_has_node(c["tree"], (ast.For, ast.ListComp, ast.GeneratorExp)) or _has_call(c["tree"], "zip"))
            )
        cell = _latest_cell(cells, _pred)
        if cell is None:
            cell = _latest_cell(
                cells,
                lambda c: (
                    not (c["top_names"] & excluded)
                    and not _has_even_step(c["tree"])
                    and _has_call(c["tree"], "print")
                    and (_has_node(c["tree"], (ast.For, ast.ListComp, ast.GeneratorExp)) or _has_call(c["tree"], "zip"))
                    and any(isinstance(n, ast.List) for n in ast.walk(c["tree"]))
                ),
            )
        sb = _run_cell_sandbox(cell)
        if sb is None or not sb["_lines"]:
            return False, "請在 9-4-4 練習題縱向計算第 0 與第 1 直行加總並以 [col0_sum, col1_sum] 印出！"
        m = sb.get("grid") if _is_2d(sb.get("grid"), (int, float)) else _first_2d_int(sb)
        if not _is_2d(m, (int, float)):
            return False, "請宣告二維數值陣列 grid 並計算各直行加總！"
        col_sums = [sum(m[r][c] for r in range(len(m))) for c in range(len(m[0]))]
        out_clean = sb["_stdout"].replace(" ", "")
        if str(col_sums).replace(" ", "") in out_clean:
            return True, f"直行縱向加總輸出完全正確（{col_sums}）！"
        return False, f"請確認輸出格式為串列：{col_sums}"

    def _check_944_chal(_g):
        excluded = {"mat094", "symbols", "sales", "matrix_data", "scores", "mat1", "table", "mat2", "depth", "gd094", "sc094", "gd11"}
        def _pred(c):
            return (
                "matrix_grid" in c["top_names"]
                and not (c["top_names"] & excluded)
                and _has_call(c["tree"], "print")
                and (_has_node(c["tree"], (ast.For, ast.ListComp, ast.GeneratorExp)) or _has_call(c["tree"], "zip"))
                and (_has_call(c["tree"], "max") or _has_node(c["tree"], ast.Compare))
            )
        cell = _latest_cell(cells, _pred)
        sb = _run_cell_sandbox(cell)
        if sb is None or not _is_2d(sb.get("matrix_grid"), (int, float)):
            return False, "請在 9-4-4 挑戰題縱向走訪 matrix_grid 並印出直行最大值中的最高值！"
        m = sb["matrix_grid"]
        peak = max(max(m[r][c] for r in range(len(m))) for c in range(len(m[0])))
        if str(peak) in sb["_stdout"]:
            return True, f"直行最大值搜尋與輸出正確（{peak}）！"
        return False, f"請確認輸出包含最高峰數值 {peak}！"

    # 9-4-5
    def _check_945_demo(g):
        if g.get("demo_mv094") == 990 and g.get("demo_max_r") == 1 and g.get("demo_max_c") == 1:
            return True, "已執行 9-4-5 範例：全網格最高峰與座標探測！"
        if _latest_cell(cells, lambda c: "demo_mv094" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-4-5 範例：全網格最高峰與座標探測！"
        return False, "請先點擊 9-4-5 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_945_fill(g):
        cell = _latest_cell(cells, lambda c: "depth" in c["top_names"] and "min_val094" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if (
                sb is not None
                and sb.get("min_val094") == 4
                and sb.get("min_r") == 1
                and sb.get("min_c") == 1
                and "4" in sb["_stdout"]
                and "(1, 1)" in sb["_stdout"]
            ):
                return True, "全域最小值與座標定位填空正確！"
            return False, "請在 9-4-5 填空題補齊 min_val094 與座標 r, c！"
        if not cells and g.get("min_val094") == 4 and g.get("min_r") == 1 and g.get("min_c") == 1:
            return True, "全域最小值與座標定位填空正確！"
        return False, "請在 9-4-5 填空題完成填空並執行！"

    def _check_945_prac(_g):
        cell = _latest_cell(
            cells,
            lambda c: "gd094" in c["top_names"] and _has_node(c["tree"], ast.For) and _has_node(c["tree"], ast.Compare) and _has_call(c["tree"], "print"),
        )
        sb = _run_cell_sandbox(cell)
        if sb is None or not _is_2d(sb.get("gd094"), (int, float)):
            return False, "請在 9-4-5 練習題搜尋 gd094 最大值並輸出「最大值: X, 座標: (r, c)」！"
        m = sb["gd094"]
        best_v, best_r, best_c = m[0][0], 0, 0
        for r_i in range(len(m)):
            for c_i in range(len(m[r_i])):
                if m[r_i][c_i] > best_v:
                    best_v, best_r, best_c = m[r_i][c_i], r_i, c_i
        out_clean = sb["_stdout"].replace(" ", "")
        if f"最大值:{best_v}" in out_clean and f"({best_r},{best_c})" in out_clean:
            return True, f"最大值與座標搜尋正確（{best_v} at ({best_r}, {best_c})）！"
        return False, f"請確認輸出格式包含「最大值: {best_v}, 座標: ({best_r}, {best_c})」！"

    def _check_945_chal(_g):
        excluded = {"mat094", "symbols", "sales", "matrix_data", "scores", "mat1", "table", "mat2", "matrix_grid", "depth", "gd094", "sc094", "gd11"}
        def _has_cnt(tree):
            if _has_node(tree, ast.AugAssign):
                return True
            if _has_call(tree, "sum"):
                return True
            return any(isinstance(n, ast.Attribute) and n.attr == "count" for n in ast.walk(tree))
        def _pred(c):
            return (
                not (c["top_names"] & excluded)
                and not _has_node(c["tree"], (ast.Div, ast.FloorDiv, ast.Mult))
                and _has_call(c["tree"], "print")
                and (_has_call(c["tree"], "max") or _has_node(c["tree"], ast.Compare))
                and _has_cnt(c["tree"])
            )
        cell = _latest_cell(cells, _pred)
        sb = _run_cell_sandbox(cell)
        if sb is None or not sb["_lines"]:
            return False, "請在 9-4-5 挑戰題找出最高峰數值並統計它在全圖出現幾次！"
        m = _first_2d_int(sb)
        if not _is_2d(m, (int, float)):
            return False, "請宣告一個二維數值陣列並找出最高峰出現次數！"
        peak = max(v for row in m for v in row)
        cnt = sum(1 for row in m for v in row if v == peak)
        if str(cnt) in _extract_ints(sb["_stdout"]):
            return True, f"最高峰數值（{peak}）與出現次數（{cnt} 次）統計正確！"
        return False, f"請確認輸出包含最高峰 {peak} 出現的次數 {cnt}！"

    # 9-4-6
    def _check_946_demo(g):
        if g.get("demo_wcnt") == 4:
            return True, "已執行 9-4-6 範例：農田積水區域計數！"
        if _latest_cell(cells, lambda c: "demo_wcnt" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-4-6 範例：農田積水區域計數！"
        return False, "請先點擊 9-4-6 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_946_fill(g):
        cell = _latest_cell(cells, lambda c: "sc094" in c["top_names"] and "fail_count" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("fail_count") == 3 and "3" in sb["_stdout"]:
                return True, "不及格科目人次條件計數填空正確！"
            return False, "請在 9-4-6 填空題填入 60 與 1（< 60 與 += 1）！"
        if not cells and g.get("fail_count") == 3:
            return True, "不及格科目人次條件計數填空正確！"
        return False, "請在 9-4-6 填空題完成填空並執行！"

    def _check_946_prac(_g):
        cell = _latest_cell(cells, lambda c: "gd11" in c["top_names"] and _has_call(c["tree"], "print"))
        sb = _run_cell_sandbox(cell)
        if sb is None or not _is_2d(sb.get("gd11"), int):
            return False, "請在 9-4-6 練習題統計 gd11 中所有偶數的個數並印出！"
        if not _has_node(cell["tree"], (ast.Mod, ast.BitAnd)):
            return False, "請使用 % 2 == 0（或 & 1）判斷偶數！"
        cnt = sum(1 for row in sb["gd11"] for v in row if v % 2 == 0)
        if str(cnt) in _extract_ints(sb["_stdout"]):
            return True, f"偶數個數統計與輸出完全正確（{cnt}）！"
        return False, f"請確認輸出偶數個數為 {cnt}！"

    def _check_946_chal(_g):
        excluded = {"mat094", "symbols", "sales", "matrix_data", "scores", "mat1", "table", "mat2", "matrix_grid", "depth", "gd094", "sc094", "gd11"}
        def _pred(c):
            return (
                not (c["top_names"] & excluded)
                and _has_call(c["tree"], "print")
                and _has_node(c["tree"], (ast.Div, ast.FloorDiv, ast.Mult))
                and _has_node(c["tree"], ast.Compare)
            )
        cell = _latest_cell(cells, _pred)
        sb = _run_cell_sandbox(cell)
        if sb is None or not sb["_lines"]:
            return False, "請在 9-4-6 挑戰題計算全圖平均值並統計大於平均值的元素個數！"
        m = sb.get("matrix") if _is_2d(sb.get("matrix"), (int, float)) else _first_2d_int(sb)
        if not _is_2d(m, (int, float)):
            return False, "請宣告二維數值陣列 matrix 並統計大於平均值的元素個數！"
        vals = [v for row in m for v in row]
        avg = sum(vals) / len(vals)
        cnt = sum(1 for v in vals if v > avg)
        if str(cnt) in _extract_ints(sb["_stdout"]):
            return True, f"大於平均值（{avg:g}）之元素個數統計正確（{cnt}）！"
        return False, f"請確認輸出包含大於平均值 {avg:g} 的元素個數 {cnt}！"

    # 題目檢驗清單：v2 新制 24 題（範例 25 + 填空 25 + 練習 25 + 挑戰 25 = 100）
    test_cases = [
        # 9-4-1 (5/5/5/5 = 20)
        ("9-4-1", "範例題", "執行範例：雙重迴圈座標軌跡視覺化 (demo_gd094)", 5, ("demo_gd094",), _check_941_demo),
        ("9-4-1", "填空題", "雙重迴圈走訪 range(R) 與 range(C)", 5, (), _check_941_fill),
        ("9-4-1", "練習題", "雙重迴圈走訪 mat094 並同行印出元素", 5, ("mat094",), _check_941_prac),
        ("9-4-1", "挑戰題", "雙重迴圈只印出第 1 列 (r == 1) 字元", 5, ("symbols",), _check_941_chal),

        # 9-4-2 (4/4/4/4 = 16)
        ("9-4-2", "範例題", "執行範例：學生成績單橫列直接統計 (demo_rsms)", 4, ("demo_rsms",), _check_942_demo),
        ("9-4-2", "填空題", "直接走訪每一列並使用 sum(row)", 4, ("sales", "total"), _check_942_fill),
        ("9-4-2", "練習題", "走訪每一列印出全距 (max - min)", 4, ("matrix_data",), _check_942_prac),
        ("9-4-2", "挑戰題", "找出哪一橫列的總和最大 scores", 4, ("scores",), _check_942_chal),

        # 9-4-3 (4/4/4/4 = 16)
        ("9-4-3", "範例題", "執行範例：帶編號橫列統計報表 (demo_sc11)", 4, ("demo_sc11",), _check_943_demo),
        ("9-4-3", "填空題", "索引走訪 range(R11) 與 mat1[r]", 4, ("mat1", "R11", "highest"), _check_943_fill),
        ("9-4-3", "練習題", "走訪 table 列總和 >= 100 印出達標訊息", 4, ("table",), _check_943_prac),
        ("9-4-3", "挑戰題", "偶數列索引 (r % 2 == 0) 加總", 4, (), _check_943_chal),

        # 9-4-4 (4/4/4/4 = 16)
        ("9-4-4", "範例題", "執行範例：直行固定縱向累加統計 (demo_ssms)", 4, ("demo_ssms",), _check_944_demo),
        ("9-4-4", "填空題", "縱向走訪累加 mat2[r][c]", 4, ("mat2", "col_sum"), _check_944_fill),
        ("9-4-4", "練習題", "計算第 0 與第 1 直行加總並輸出串列", 4, (), _check_944_prac),
        ("9-4-4", "挑戰題", "縱向走訪找出直行最大值最高峰", 4, ("matrix_grid",), _check_944_chal),

        # 9-4-5 (4/4/4/4 = 16)
        ("9-4-5", "範例題", "執行範例：全網格最高峰探測 (demo_mv094)", 4, ("demo_mv094", "demo_max_r", "demo_max_c"), _check_945_demo),
        ("9-4-5", "填空題", "搜尋最小值與座標 (min_val094, min_r, min_c)", 4, ("min_val094", "min_r", "min_c"), _check_945_fill),
        ("9-4-5", "練習題", "搜尋 gd094 最大值與座標", 4, ("gd094",), _check_945_prac),
        ("9-4-5", "挑戰題", "搜尋最高峰數值並統計出現次數", 4, (), _check_945_chal),

        # 9-4-6 (4/4/4/4 = 16)
        ("9-4-6", "範例題", "執行範例：農田積水區域計數 (demo_wcnt)", 4, ("demo_wcnt",), _check_946_demo),
        ("9-4-6", "填空題", "統計不及格科目人次 (sc094 < 60)", 4, ("sc094", "fail_count"), _check_946_fill),
        ("9-4-6", "練習題", "統計 gd11 網格偶數總個數", 4, ("gd11",), _check_946_prac),
        ("9-4-6", "挑戰題", "統計大於全圖平均值的元素個數", 4, (), _check_946_chal),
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
    print(" 📊 《PythAPCS123》單元 9-4：二維網格雙重走訪與行列統計 —— 自動評分報告")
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
        "unit": "9-4",
        "unit_title": "二維網格雙重走訪與行列統計",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_9_4.py",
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
auto_grade_unit_9_4()

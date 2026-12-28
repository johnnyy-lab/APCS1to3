# ==============================================================================
# 🧪 《PythAPCS123》單元 9-9：網格防護與動態模擬：哨兵加框與雙矩陣快照（APCS f313 專題） —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_9_9.py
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
NOTEBOOK_FILE = "PythAPCS123_9-9_grid_padding_and_simulation_apcs_f313.ipynb"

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


def auto_grade_unit_9_9(env=None):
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
        return any(f"9.9.{i}" in first for i in range(1, 7))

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

    # 9-9-1
    def _check_991_demo(g):
        expected = [
            [-1, -1, -1, -1, -1],
            [-1, 10, 20, 30, -1],
            [-1, 40, 50, 60, -1],
            [-1, -1, -1, -1, -1],
        ]
        if g.get("demo_pgd") == expected:
            return True, "已執行 9-9-1 範例：2x3 矩陣加上 -1 哨兵防護外框！"
        if _latest_cell(cells, lambda c: "demo_pgd" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-9-1 範例：2x3 矩陣加上 -1 哨兵防護外框！"
        return False, "請先點擊 9-9-1 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_991_fill(g):
        cell = _latest_cell(cells, lambda c: "A099" in c["top_names"] and "padded" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            p = sb.get("padded") if sb else None
            if (
                isinstance(p, list)
                and len(p) == 5
                and len(p[0]) == 5
                and p[0] == [0, 0, 0, 0, 0]
                and p[1] == [0, 1, 2, 3, 0]
            ):
                return True, "哨兵保護外牆尺寸 (R099 + 2) x (C099 + 2) 填空正確！"
            return False, "請在 9-9-1 填空題填入 2 與 2（C099 + 2 與 R099 + 2）！"
        p = g.get("padded")
        if not cells and isinstance(p, list) and len(p) == 5 and p[0] == [0, 0, 0, 0, 0]:
            return True, "哨兵保護外牆填空正確！"
        return False, "請在 9-9-1 填空題完成填空並執行！"

    def _check_991_prac(_g):
        return _check_io_problem(
            ("9.9.1", "練習"),
            [
                (["2 2", "5 6", "7 8"], ["99 99 99 99", "99 5 6 99", "99 7 8 99", "99 99 99 99"]),
                (["1 3", "1 2 3"], ["99 99 99 99 99", "99 1 2 3 99", "99 99 99 99 99"]),
            ],
            "外牆 99 包覆器對拍完全正確！",
            "請在 9-9-1 練習題將矩陣四周包上一圈 99 哨兵外牆並輸出！",
        )

    def _check_991_chal(_g):
        return _check_io_problem(
            ("9.9.1", "挑戰"),
            [
                (["2 3", "10 20 30", "40 50 60", "0 0"], ["20 40"]),
                (["3 3", "1 2 3", "4 5 6", "7 8 9", "1 1"], ["2 4 6 8"]),
            ],
            "哨兵免邊界四鄰居走訪對拍完全正確！",
            "請在 9-9-1 挑戰題以 -1 外牆免邊界檢查印出所有 != -1 的四相鄰數值！",
            order_insensitive=True,
        )

    # 9-9-2
    def _check_992_demo(g):
        if g.get("demo_rgd") == [[10, 20], [30, 40]]:
            return True, "已執行 9-9-2 範例：加框走訪核心與剝除外牆還原！"
        if _latest_cell(cells, lambda c: "demo_rgd" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-9-2 範例：加框走訪核心與剝除外牆還原！"
        return False, "請先點擊 9-9-2 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_992_fill(g):
        expected = [[0, 0, 0, 0], [0, 6, 7, 0], [0, 8, 9, 0], [0, 0, 0, 0]]
        cell = _latest_cell(cells, lambda c: "pddd_brd" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("pddd_brd") == expected:
                return True, "加框矩陣核心區域走訪範圍 pddd_brd 填空正確！"
            return False, "請在 9-9-2 填空題補齊 R 與 C（range(1, R + 1) 與 range(1, C + 1)）！"
        if not cells and g.get("pddd_brd") == expected:
            return True, "加框矩陣核心區域走訪範圍填空正確！"
        return False, "請在 9-9-2 填空題完成填空並執行！"

    def _check_992_prac(_g):
        return _check_io_problem(
            ("9.9.2", "練習"),
            [
                (["2 3", "1 2 3", "4 5 6"], ["2 4 6", "8 10 12"]),
                (["1 2", "7 9"], ["14 18"]),
            ],
            "加框去框流水線對拍完全正確！",
            "請在 9-9-2 練習題加框 0、核心乘 2 後剝除外牆輸出原尺寸矩陣！",
        )

    def _check_992_chal(_g):
        return _check_io_problem(
            ("9.9.2", "挑戰"),
            [
                (["3 3", "0 0 0", "0 9 0", "0 0 0"], ["Border Intact"]),
                (["3 3", "0 0 0", "0 9 1", "0 0 0"], ["Border Damaged"]),
            ],
            "外牆哨兵安全性檢查對拍完全正確！",
            "請在 9-9-2 挑戰題驗證四周外圍是否全為 0（Border Intact / Border Damaged）！",
        )

    # 9-9-3
    def _check_993_demo(g):
        if g.get("demo_wdt") == [125, 75] and g.get("demo_cdt") == [100, 100]:
            return True, "已執行 9-9-3 範例：原地修改污染 vs 快照正確結果對比！"
        if _latest_cell(cells, lambda c: "demo_cdt" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-9-3 範例：原地修改污染 vs 快照正確結果對比！"
        return False, "請先點擊 9-9-3 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_993_fill(g):
        cell = _latest_cell(cells, lambda c: "gd62" in c["top_names"] and "snapshot" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if (
                sb is not None
                and sb.get("gd62")[0][0] == 25
                and sb.get("snapshot")[0][0] == 10
                and sb["snapshot"][0] is not sb["gd62"][0]
            ):
                return True, "深拷貝快照 [row.copy() for row in gd62] 填空正確！"
            return False, "請在 9-9-3 填空題填入 copy！"
        if not cells and isinstance(g.get("gd62"), list) and g["gd62"][0][0] == 25:
            return True, "深拷貝快照填空正確！"
        return False, "請在 9-9-3 填空題完成填空並執行！"

    def _check_993_prac(_g):
        return _check_io_problem(
            ("9.9.3", "練習"),
            [
                (["3", "100 100 100"], ["90 100 110"]),
                (["2", "50 0"], ["45 5"]),
                (["3", "100 0 0"], ["90 10 0"]),
            ],
            "一維擴散無污染檢驗器對拍完全正確！",
            "請在 9-9-3 練習題使用快照備份法避免原地修改污染，輸出擴散後串列！",
        )

    def _check_993_chal(_g):
        return _check_io_problem(
            ("9.9.3", "挑戰"),
            [
                (["3", "100 0 0"], ["Contaminated"]),
                (["3", "5 5 5"], ["Same"]),
                (["2", "50 0"], ["Same"]),
            ],
            "污染偵測分析儀對拍完全正確！",
            "請在 9-9-3 挑戰題比較原地修改與快照法結果，輸出 Same 或 Contaminated！",
        )

    # 9-9-4
    def _check_994_demo(g):
        if g.get("demo_gd099") == [[5, 25], [25, 45]]:
            return True, "已執行 9-9-4 範例：Delta 增減量矩陣收支登記與結算！"
        if _latest_cell(cells, lambda c: "demo_delta" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-9-4 範例：Delta 增減量矩陣收支登記與結算！"
        return False, "請先點擊 9-9-4 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_994_fill(g):
        expected = [[80, 200], [300, 420]]
        cell = _latest_cell(cells, lambda c: "P099" in c["top_names"] and "delta" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("P099") == expected:
                return True, "Delta 矩陣結算回 P099 填空正確！"
            return False, "請在 9-9-4 填空題填入 delta！"
        if not cells and g.get("P099") == expected:
            return True, "Delta 矩陣結算填空正確！"
        return False, "請在 9-9-4 填空題完成填空並執行！"

    def _check_994_prac(_g):
        return _check_io_problem(
            ("9.9.4", "練習"),
            [
                (["0 50 0", "40 100 60", "0 70 0"], ["0 45 0", "36 122 54", "0 63 0"]),
                (["0 10 0", "10 0 10", "0 10 0"], ["0 9 0", "9 4 9", "0 9 0"]),
            ],
            "多點匯聚 Delta 結算器對拍完全正確！",
            "請在 9-9-4 練習題用 Delta 矩陣結算四鄰居匯入 10% 至 (1, 1) 並輸出 3x3 矩陣！",
        )

    def _check_994_chal(_g):
        def _ast_ok(c):
            consts = {n.value for n in ast.walk(c["tree"]) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
            has_cmp = any(isinstance(n, ast.Compare) for n in ast.walk(c["tree"]))
            has_upd = any(isinstance(n, (ast.AugAssign, ast.Sub)) for n in ast.walk(c["tree"]))
            has_cons = any("Conserved" in s for s in consts)
            has_leak = any("Leaked" in s for s in consts)
            return has_cmp and has_upd and has_cons and has_leak
        return _check_io_problem(
            ("9.9.4", "挑戰"),
            [
                (["0 50 0", "40 100 60", "0 70 0"], ["Conserved: 320"]),
                (["0 10 0", "10 0 10", "0 10 0"], ["Conserved: 40"]),
            ],
            "質量守恆驗證員對拍完全正確！",
            "請在 9-9-4 挑戰題實際執行流動結算並比對前後總和，輸出 Conserved: 總和 或 Leaked！",
            extra_ast_ok=_ast_ok,
        )

    # 9-9-5
    def _check_995_demo(g):
        if g.get("demo_gd14") == [[30, 10], [10, 0]]:
            return True, "已執行 9-9-5 範例：單回合四方向人口擴散演算法！"
        if _latest_cell(cells, lambda c: "demo_gd14" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-9-5 範例：單回合四方向人口擴散演算法！"
        return False, "請先點擊 9-9-5 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_995_fill(g):
        cell = _latest_cell(cells, lambda c: "pop_val" in c["top_names"] and "flw_dir" in c["top_names"] and "vld_nghb" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell, pre_env={"delta": [[0, 0], [0, 0]]})
            if (
                sb is not None
                and sb.get("flw_dir") == 4
                and sb.get("total_out") == 8
                and sb.get("delta") == [[-8, 4], [4, 0]]
            ):
                return True, "擴散計算與 Delta 登記片段填空正確！"
            return False, "請在 9-9-5 填空題補齊 pop_val、k、total_out 與 flw_dir！"
        if not cells and g.get("flw_dir") == 4 and g.get("total_out") == 8:
            return True, "擴散計算與 Delta 登記填空正確！"
        return False, "請在 9-9-5 填空題完成填空並執行！"

    def _check_995_prac(_g):
        return _check_io_problem(
            ("9.9.5", "練習"),
            [
                (["2 2 4", "40 -1", "0 0"], ["30 -1", "10 0"]),
                (["1 3 2", "20 0 0"], ["10 10 0"]),
            ],
            "單回合避難所擴散結算對拍完全正確！",
            "請在 9-9-5 練習題排除 -1 障礙並執行單回合擴散結算後輸出地圖！",
        )

    def _check_995_chal(_g):
        return _check_io_problem(
            ("9.9.5", "挑戰"),
            [
                (["2 3 4", "10 -1 40", "-1 -1 0"], ["1"]),
                (["1 2 2", "20 0"], ["0"]),
            ],
            "多障礙物孤島零擴散檢驗對拍完全正確！",
            "請在 9-9-5 挑戰題統計擴散後人口 > 0 且數值完全未變動的格數！",
        )

    # 9-9-6
    def _check_996_demo(g):
        if g.get("demo_mpop") == 0 and g.get("demo_mp099") == 20:
            return True, "已執行 9-9-6 範例：APCS f313 多回合人口遷移演示！"
        if _latest_cell(cells, lambda c: "demo_gd15" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-9-6 範例：APCS f313 多回合人口遷移演示！"
        return False, "請先點擊 9-9-6 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_996_fill(g):
        cell = _latest_cell(cells, lambda c: "min_val099" in c["top_names"] and "max_val099" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell, pre_env={"R": 2, "C": 3, "grid": [[-1, 5, 20], [10, -1, 3]]})
            if sb is not None and sb.get("min_val099") == 3 and sb.get("max_val099") == 20:
                return True, "APCS f313 排除 -1 極值搜尋片段填空正確！"
            return False, "請在 9-9-6 填空題補齊 -1 與 max_val099！"
        if not cells and g.get("min_val099") is not None and g.get("max_val099") is not None:
            return True, "APCS f313 排除 -1 極值搜尋填空正確！"
        return False, "請在 9-9-6 填空題完成填空並執行！"

    def _check_996_prac(_g):
        return _check_io_problem(
            ("9.9.6", "練習"),
            [
                (["3 3 5 2", "0 50 0", "-1 0 50", "0 0 0"], ["0 20"]),
                (["2 2 10 1", "100 -1", "-1 50"], ["50 100"]),
            ],
            "APCS f313 人口遷移真題實戰對拍完全正確！",
            "請在 9-9-6 練習題模擬 m 回合人口遷移，同一行輸出最少與最多人口（不含 -1）！",
        )

    def _check_996_chal(_g):
        return _check_io_problem(
            ("9.9.6", "挑戰"),
            [
                (["2 2 10 5", "5 5", "5 5"], ["1"]),
                (["3 3 5 2", "0 50 0", "-1 0 50", "0 0 0"], ["-1"]),
                (["1 2 5 10", "5 0"], ["2"]),
            ],
            "人口穩定收斂回合檢測器對拍完全正確！",
            "請在 9-9-6 挑戰題輸出第一個無人口流動的回合數 t，未收斂輸出 -1！",
        )

    # 題目檢驗清單：v2 新制 24 題（範例 25 + 填空 25 + 練習 25 + 挑戰 25 = 100）
    test_cases = [
        # 9-9-1 (5/5/5/5 = 20)
        ("9-9-1", "範例題", "執行範例：加上 -1 哨兵防護外框", 5, ("demo_pgd",), _check_991_demo),
        ("9-9-1", "填空題", "建構 3x3 網格 0 哨兵保護外牆 padded", 5, ("A099", "padded"), _check_991_fill),
        ("9-9-1", "練習題", "外牆 99 包覆器", 5, (), _check_991_prac),
        ("9-9-1", "挑戰題", "哨兵免邊界四鄰居走訪測試", 5, (), _check_991_chal),

        # 9-9-2 (4/4/4/4 = 16)
        ("9-9-2", "範例題", "執行範例：核心走訪與剝除外牆", 4, ("demo_rgd",), _check_992_demo),
        ("9-9-2", "填空題", "核心區域加 5 與去框輸出 pddd_brd", 4, ("pddd_brd",), _check_992_fill),
        ("9-9-2", "練習題", "加框去框流水線（核心乘 2）", 4, (), _check_992_prac),
        ("9-9-2", "挑戰題", "外牆哨兵安全性檢查", 4, (), _check_992_chal),

        # 9-9-3 (4/4/4/4 = 16)
        ("9-9-3", "範例題", "執行範例：原地修改污染 vs 快照對比", 4, ("demo_wdt", "demo_cdt"), _check_993_demo),
        ("9-9-3", "填空題", "深拷貝快照避免資料污染 snapshot", 4, ("gd62", "snapshot"), _check_993_fill),
        ("9-9-3", "練習題", "一維擴散無污染檢驗器", 4, (), _check_993_prac),
        ("9-9-3", "挑戰題", "污染偵測分析儀", 4, (), _check_993_chal),

        # 9-9-4 (4/4/4/4 = 16)
        ("9-9-4", "範例題", "執行範例：Delta 矩陣收支登記與結算", 4, ("demo_gd099", "demo_delta"), _check_994_demo),
        ("9-9-4", "填空題", "Delta 矩陣結算回 P099", 4, ("P099", "delta"), _check_994_fill),
        ("9-9-4", "練習題", "多點匯聚 Delta 結算器", 4, (), _check_994_prac),
        ("9-9-4", "挑戰題", "質量守恆驗證員", 4, (), _check_994_chal),

        # 9-9-5 (4/4/4/4 = 16)
        ("9-9-5", "範例題", "執行範例：單回合四方向人口擴散", 4, ("demo_gd14",), _check_995_demo),
        ("9-9-5", "填空題", "擴散計算與 Delta 登記片段", 4, ("flw_dir", "total_out"), _check_995_fill),
        ("9-9-5", "練習題", "單回合避難所擴散結算", 4, (), _check_995_prac),
        ("9-9-5", "挑戰題", "多障礙物孤島零擴散檢驗", 4, (), _check_995_chal),

        # 9-9-6 (4/4/4/4 = 16)
        ("9-9-6", "範例題", "執行範例：APCS f313 多回合遷移演示", 4, ("demo_mpop", "demo_mp099"), _check_996_demo),
        ("9-9-6", "填空題", "APCS f313 排除 -1 極值搜尋片段", 4, ("min_val099", "max_val099"), _check_996_fill),
        ("9-9-6", "練習題", "APCS f313 人口遷移真題實戰", 4, (), _check_996_prac),
        ("9-9-6", "挑戰題", "人口穩定收斂回合檢測器", 4, (), _check_996_chal),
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
    print(" 📊 《PythAPCS123》單元 9-9：網格防護與動態模擬：哨兵加框與雙矩陣快照（APCS f313 專題） —— 自動評分報告")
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
        "unit": "9-9",
        "unit_title": "網格防護與動態模擬：哨兵加框與雙矩陣快照（APCS f313 專題）",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_9_9.py",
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
auto_grade_unit_9_9()

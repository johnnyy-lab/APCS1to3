# ==============================================================================
# 🧪 《PythAPCS123》單元 9-8：網格射線掃描（Raycasting）與連線阻擋（APCS g596 專題） —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_9_8.py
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
NOTEBOOK_FILE = "PythAPCS123_9-8_grid_raycasting_and_apcs_g596.ipynb"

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


def auto_grade_unit_9_8(env=None):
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
        return any(f"9.8.{i}" in first for i in range(1, 7))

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

    # 9-8-1
    def _check_981_demo(g):
        if g.get("demo_s098") == 5:
            return True, "已執行 9-8-1 範例：向右發射射線軌跡推進！"
        if _latest_cell(cells, lambda c: "demo_crr_r" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-8-1 範例：向右發射射線軌跡推進！"
        return False, "請先點擊 9-8-1 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_981_fill(g):
        cell = _latest_cell(cells, lambda c: "dr098" in c["top_names"] and "dc098" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            out = sb["_stdout"] if sb else ""
            if (
                sb is not None
                and sb.get("dr098") == 1
                and sb.get("curr_r") == 6
                and all(p in out for p in ("(2, 3)", "(3, 3)", "(4, 3)", "(5, 3)"))
            ):
                return True, "向下發射射線向量與推進更新填空正確！"
            return False, "請在 9-8-1 填空題補齊 1、R、dr098 與 dc098！"
        if not cells and g.get("dr098") == 1 and g.get("curr_r") == 6:
            return True, "向下發射射線向量與推進更新填空正確！"
        return False, "請在 9-8-1 填空題完成填空並執行！"

    def _check_981_prac(_g):
        return _check_io_problem(
            ("9.8.1", "練習"),
            [
                (["3 4", "1 2 3 4", "5 6 7 8", "9 1 2 3", "1 0 0"], ["21"]),
                (["3 3", "10 20 30", "40 50 60", "70 80 90", "0 1 1"], ["130"]),
                (["2 2", "5 6", "7 8", "0 1 0"], ["0"]),
            ],
            "單向射線點數累加器對拍完全正確！",
            "請在 9-8-1 練習題沿指定方向發射射線並累加穿透格子數值（不含起點）！",
        )

    def _check_981_chal(_g):
        return _check_io_problem(
            ("9.8.1", "挑戰"),
            [
                (["3 3", "1 20 3", "4 5 6", "7 8 9", "2 1"], ["25"]),
                (["2 3", "10 20 1", "1 1 1", "0 2"], ["30"]),
            ],
            "向左與向上雙向射線取大對拍完全正確！",
            "請在 9-8-1 挑戰題比較向左與向上兩條射線總和並輸出較大值！",
        )

    # 9-8-2
    def _check_982_demo(g):
        if g.get("demo_cr098") == 4 and g.get("demo_cc098") == 4:
            return True, "已執行 9-8-2 範例：通用邊界防護斜角射線！"
        if _latest_cell(cells, lambda c: "demo_cr098" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-8-2 範例：通用邊界防護斜角射線！"
        return False, "請先點擊 9-8-2 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_982_fill(g):
        cell = _latest_cell(cells, lambda c: "crr_r098" in c["top_names"] and "crr_c098" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            out = sb["_stdout"] if sb else ""
            if (
                sb is not None
                and sb.get("crr_r098") == -1
                and sb.get("crr_c098") == 2
                and "撞牆" in out
                and all(p in out for p in ("(2, 2)", "(1, 2)", "(0, 2)"))
            ):
                return True, "向上射線撞牆終止 break 填空正確！"
            return False, "請在 9-8-2 填空題補齊 R、C 與 break！"
        if not cells and g.get("crr_r098") == -1 and g.get("crr_c098") == 2:
            return True, "向上射線撞牆終止填空正確！"
        return False, "請在 9-8-2 填空題完成填空並執行！"

    def _check_982_prac(_g):
        return _check_io_problem(
            ("9.8.2", "練習"),
            [
                (["5 5", "2 2", "0 1"], ["2"]),
                (["4 6", "0 3", "-1 0"], ["0"]),
                (["4 5", "1 1", "1 1"], ["2"]),
            ],
            "邊界阻斷射線長度計數器對拍完全正確！",
            "請在 9-8-2 練習題輸出射線在地圖內能跨出的有效步數（不含起點）！",
        )

    def _check_982_chal(_g):
        return _check_io_problem(
            ("9.8.2", "挑戰"),
            [
                (["5 6", "1 2"], ["1 3 2 3"]),
                (["3 4", "0 0"], ["0 2 0 3"]),
            ],
            "四邊界撞擊距離雷達對拍完全正確！",
            "請在 9-8-2 挑戰題依序輸出上、下、左、右至邊界的有效步數！",
        )

    # 9-8-3
    def _check_983_demo(g):
        if g.get("demo_hfnd") is True and g.get("demo_hpos") == (1, 2):
            return True, "已執行 9-8-3 範例：向右發射雷射擊中障礙物！"
        if _latest_cell(cells, lambda c: "demo_hfnd" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-8-3 範例：向右發射雷射擊中障礙物！"
        return False, "請先點擊 9-8-3 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_983_fill(g):
        cell = _latest_cell(cells, lambda c: "brd098" in c["top_names"] and "hit_row" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("hit_row") == 2 and sb.get("curr_r") == 2:
                return True, "向下探測第一個障礙物 break 中斷填空正確！"
            return False, "請在 9-8-3 填空題補齊 break、dr 與 dc（遇第一個障礙物必須停止）！"
        if not cells and g.get("hit_row") == 2:
            return True, "向下探測第一個障礙物填空正確！"
        return False, "請在 9-8-3 填空題完成填空並執行！"

    def _check_983_prac(_g):
        return _check_io_problem(
            ("9.8.3", "練習"),
            [
                (["3 5", "0 0 0 0 0", "0 0 0 1 0", "0 0 0 0 0", "1 1", "0 1"], ["2"]),
                (["3 3", "0 1 0", "0 0 0", "0 0 0", "2 0", "-1 0"], ["-1"]),
            ],
            "尋找最近障礙物距離對拍完全正確！",
            "請在 9-8-3 練習題輸出擊中第一個石頭的步數距離，出界輸出 -1！",
            alt_cases_list=[[
                (["3 5", "0 0 0 0 0", "0 0 0 1 0", "0 0 0 0 0", "1 1 0 1"], ["2"]),
                (["3 3", "0 1 0", "0 0 0", "0 0 0", "2 0 -1 0"], ["-1"]),
            ]],
        )

    def _check_983_chal(_g):
        return _check_io_problem(
            ("9.8.3", "挑戰"),
            [
                (["1 5", "0 1 0 1 0", "0 0", "0 1"], ["0 3"]),
                (["1 5", "0 0 2 1 0", "0 0", "0 1"], ["0 2"]),
                (["1 4", "0 1 0 0", "0 0", "0 1"], ["Out of Bounds"]),
            ],
            "射線穿透 1 次普通障礙測試員對拍完全正確！",
            "請在 9-8-3 挑戰題實作穿透 1 次普通障礙(1)、遇第 2 個 1 或鋼鐵牆(2)停止，出界輸出 Out of Bounds！",
            alt_cases_list=[[
                (["1 5", "0 1 0 1 0", "0 0 0 1"], ["0 3"]),
                (["1 5", "0 0 2 1 0", "0 0 0 1"], ["0 2"]),
                (["1 4", "0 1 0 0", "0 0 0 1"], ["Out of Bounds"]),
            ]],
        )

    # 9-8-4
    def _check_984_demo(g):
        obj = g.get("demo_gd11")
        if isinstance(obj, list) and len(obj) == 4 and all(isinstance(r, list) and len(r) == 4 for r in obj):
            return True, "已執行 9-8-4 範例：十字雷射四方向最近目標掃描！"
        if _latest_cell(cells, lambda c: "demo_gd11" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-8-4 範例：十字雷射四方向最近目標掃描！"
        return False, "請先點擊 9-8-4 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_984_fill(g):
        cell = _latest_cell(cells, lambda c: "dr12" in c["top_names"] and "dc12" in c["top_names"] and "lit_count" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("lit_count") == 8:
                return True, "十字四方向照射空地格數 lit_count 填空正確！"
            return False, "請在 9-8-4 填空題填入方向索引 d（dr12[d] 與 dc12[d]）！"
        if not cells and g.get("lit_count") == 8:
            return True, "十字四方向照射空地格數填空正確！"
        return False, "請在 9-8-4 填空題完成填空並執行！"

    def _check_984_prac(_g):
        return _check_io_problem(
            ("9.8.4", "練習"),
            [
                (["3 5", "0 1 0 1 0", "1 0 1 1 0", "0 1 0 0 0", "1 1"], ["5"]),
                (["3 3", "0 0 0", "0 0 0", "0 0 0", "1 1"], ["0"]),
                (["3 3", "0 1 0", "0 1 0", "0 0 0", "1 1"], ["1"]),
            ],
            "十字雷射滅怪器對拍完全正確！",
            "請在 9-8-4 練習題統計從 (r, c) 向四向穿透消滅的怪物總數（不含起點）！",
        )

    def _check_984_chal(_g):
        return _check_io_problem(
            ("9.8.4", "挑戰"),
            [
                (["3 3", "0 1 0", "1 0 1", "0 1 0"], ["4"]),
                (["2 2", "1 1", "1 1"], ["0"]),
            ],
            "最佳雷射塔選址對拍完全正確！",
            "請在 9-8-4 挑戰題只在平地 (0) 建塔，輸出最大擊殺數（全無平地輸出 0）！",
        )

    # 9-8-5
    def _check_985_demo(g):
        obj = g.get("demo_gd12")
        if isinstance(obj, list) and len(obj) == 3 and obj[1] == [0, 9, 1, 1, 9, 0]:
            return True, "已執行 9-8-5 範例：同列雙柱區間連線染色！"
        if _latest_cell(cells, lambda c: "demo_gd12" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-8-5 範例：同列雙柱區間連線染色！"
        return False, "請先點擊 9-8-5 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_985_fill(g):
        cell = _latest_cell(cells, lambda c: "brd5" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            b = sb.get("brd5") if sb else None
            if (
                isinstance(b, list)
                and len(b) == 6
                and b[1][1] == 9
                and b[2][1] == 1
                and b[3][1] == 1
                and b[4][1] == 9
            ):
                return True, "垂直兩柱區間連線染色 brd5 填空正確！"
            return False, "請在 9-8-5 填空題補齊 max(r1, r2) 與 col！"
        b = g.get("brd5")
        if not cells and isinstance(b, list) and len(b) == 6 and b[2][1] == 1 and b[3][1] == 1:
            return True, "垂直兩柱區間連線染色填空正確！"
        return False, "請在 9-8-5 填空題完成填空並執行！"

    def _check_985_prac(_g):
        return _check_io_problem(
            ("9.8.5", "練習"),
            [
                (["2 5", "0 1 0 4"], ["0 9 1 1 9", "0 0 0 0 0"]),
                (["3 4", "2 3 2 0"], ["0 0 0 0", "0 0 0 0", "9 1 1 9"]),
            ],
            "水平連線安全染色員對拍完全正確！",
            "請在 9-8-5 練習題將兩柱設為 9、中間填為 1（注意 c1 > c2 的情況）並輸出！",
        )

    def _check_985_chal(_g):
        return _check_io_problem(
            ("9.8.5", "挑戰"),
            [
                (["5 5", "1 1 1 4", "1 2"], ["Blocked"]),
                (["5 5", "4 2 1 2", "2 2"], ["Blocked"]),
                (["5 5", "1 1 1 4", "2 2"], ["Connected"]),
            ],
            "第三柱阻擋判定對拍完全正確！",
            "請在 9-8-5 挑戰題判斷第三柱是否卡在兩柱正中間線上，輸出 Blocked 或 Connected！",
        )

    # 9-8-6
    def _check_986_demo(g):
        if g.get("demo_tcvrd") == 6:
            return True, "已執行 9-8-6 範例：APCS g596 四方向射線連線模擬！"
        if _latest_cell(cells, lambda c: "demo_tcvrd" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-8-6 範例：APCS g596 四方向射線連線模擬！"
        return False, "請先點擊 9-8-6 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_986_fill(_g):
        def _pred(c):
            return (
                not _has_io(c["tree"])
                and any(isinstance(n, ast.While) for n in ast.walk(c["tree"]))
                and "posts[curr_r][curr_c]" in c["clean"]
                and "covered[mark_r][mark_c]" in c["clean"]
            )
        cell = _latest_cell(cells, _pred)
        if cell is None:
            return False, "請在 9-8-6 填空題補齊 K 與 break！"
        base1 = {
            "R": 1, "C": 5, "r": 0, "c": 0, "d": 0,
            "dr": [0], "dc": [1], "curr_r": 0, "curr_c": 1, "steps": 1, "K": 3,
            "posts": [[True, False, False, True, True]],
            "covered": [[True, False, False, True, True]],
        }
        base2 = {
            "R": 1, "C": 5, "r": 0, "c": 0, "d": 0,
            "dr": [0], "dc": [1], "curr_r": 0, "curr_c": 1, "steps": 1, "K": 2,
            "posts": [[True, False, False, True, True]],
            "covered": [[True, False, False, True, True]],
        }
        sb1 = _run_cell_sandbox(cell, pre_env=base1)
        sb2 = _run_cell_sandbox(cell, pre_env=base2)
        ok1 = sb1 is not None and sb1["covered"][0] == [True, True, True, True, True] and sb1.get("curr_c") == 3
        ok2 = sb2 is not None and sb2["covered"][0][1] is False and sb2["covered"][0][2] is False
        if ok1 and ok2:
            return True, "APCS g596 跨距限制 K 與 break 阻擋片段填空正確！"
        return False, "請確認第一空填入 K（steps <= K），第二空填入 break！"

    def _check_986_prac(_g):
        return _check_io_problem(
            ("9.8.6", "練習"),
            [
                (["4 5 4 3", "1 1 0", "1 4 0", "3 1 0"], ["6"]),
                (["3 3 2 2", "0 0 0", "2 2 0"], ["2"]),
                (["1 6 2 2", "0 0 0", "0 4 0"], ["2"]),
            ],
            "APCS g596 單純立柱版對拍完全正確！",
            "請在 9-8-6 練習題實作 APCS g596 立柱與跨距 <= K 連線覆蓋總格數！",
        )

    def _check_986_chal(_g):
        return _check_io_problem(
            ("9.8.6", "挑戰"),
            [
                (["4 5 4 4", "1 1 0", "1 4 0", "3 1 0", "1 1 1"], ["2", "6"]),
                (["1 5 4 4", "0 0 0", "0 2 0", "0 4 0", "0 2 1"], ["5", "5"]),
                (["1 5 2 4", "0 0 0", "0 2 0", "0 4 0", "0 2 1"], ["2", "5"]),
            ],
            "APCS g596 完整版（含拔柱與歷史最大）對拍完全正確！",
            "請在 9-8-6 挑戰題支援 t=1 拔柱，並兩行輸出最終覆蓋格數與歷史最大覆蓋格數！",
        )

    # 題目檢驗清單：v2 新制 24 題（範例 25 + 填空 25 + 練習 25 + 挑戰 25 = 100）
    test_cases = [
        # 9-8-1 (5/5/5/5 = 20)
        ("9-8-1", "範例題", "執行範例：向右發射射線軌跡推進", 5, ("demo_s098",), _check_981_demo),
        ("9-8-1", "填空題", "向下發射射線向量與推進更新", 5, ("dr098", "curr_r"), _check_981_fill),
        ("9-8-1", "練習題", "單向射線點數累加器", 5, (), _check_981_prac),
        ("9-8-1", "挑戰題", "向左與向上雙向反向射線", 5, (), _check_981_chal),

        # 9-8-2 (4/4/4/4 = 16)
        ("9-8-2", "範例題", "執行範例：通用邊界防護斜角射線", 4, ("demo_cr098", "demo_cc098"), _check_982_demo),
        ("9-8-2", "填空題", "向上射線撞牆終止 break", 4, ("crr_r098", "crr_c098"), _check_982_fill),
        ("9-8-2", "練習題", "邊界阻斷射線長度計數器", 4, (), _check_982_prac),
        ("9-8-2", "挑戰題", "四邊界撞擊距離雷達", 4, (), _check_982_chal),

        # 9-8-3 (4/4/4/4 = 16)
        ("9-8-3", "範例題", "執行範例：向右雷射擊中障礙物", 4, ("demo_hfnd", "demo_hpos"), _check_983_demo),
        ("9-8-3", "填空題", "向下探測第一個障礙物 break 中斷", 4, ("brd098", "hit_row"), _check_983_fill),
        ("9-8-3", "練習題", "尋找最近障礙物距離", 4, (), _check_983_prac),
        ("9-8-3", "挑戰題", "射線穿透 1 次普通障礙測試員", 4, (), _check_983_chal),

        # 9-8-4 (4/4/4/4 = 16)
        ("9-8-4", "範例題", "執行範例：十字雷射四方向掃描", 4, ("demo_gd11",), _check_984_demo),
        ("9-8-4", "填空題", "統計十字四方向照射空地格數 lit_count", 4, ("lit_count",), _check_984_fill),
        ("9-8-4", "練習題", "十字雷射滅怪器", 4, (), _check_984_prac),
        ("9-8-4", "挑戰題", "最佳雷射塔選址", 4, (), _check_984_chal),

        # 9-8-5 (4/4/4/4 = 16)
        ("9-8-5", "範例題", "執行範例：同列雙柱區間連線染色", 4, ("demo_gd12",), _check_985_demo),
        ("9-8-5", "填空題", "垂直兩柱區間連線染色 brd5", 4, ("brd5",), _check_985_fill),
        ("9-8-5", "練習題", "水平連線安全染色員", 4, (), _check_985_prac),
        ("9-8-5", "挑戰題", "第三柱阻擋判定", 4, (), _check_985_chal),

        # 9-8-6 (4/4/4/4 = 16)
        ("9-8-6", "範例題", "執行範例：APCS g596 核心連線模擬", 4, ("demo_tcvrd",), _check_986_demo),
        ("9-8-6", "填空題", "APCS g596 跨距限制 K 與 break 片段", 4, (), _check_986_fill),
        ("9-8-6", "練習題", "APCS g596 骨牌遊戲（單純立柱版）", 4, (), _check_986_prac),
        ("9-8-6", "挑戰題", "APCS g596 完整版（含拔柱與歷史最大）", 4, (), _check_986_chal),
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
    print(" 📊 《PythAPCS123》單元 9-8：網格射線掃描（Raycasting）與連線阻擋（APCS g596 專題） —— 自動評分報告")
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
        "unit": "9-8",
        "unit_title": "網格射線掃描（Raycasting）與連線阻擋（APCS g596 專題）",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_9_8.py",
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
auto_grade_unit_9_8()

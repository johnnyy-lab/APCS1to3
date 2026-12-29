# ==============================================================================
# 🧪 《PythAPCS123》單元 11-5：全域變數在 APCS 競賽中的使用準則與除錯防禦 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_11_5.py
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
NOTEBOOK_FILE = "PythAPCS123_11-5_global_variable_and_debugging.ipynb"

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



def auto_grade_unit_11_5(env=None):
    import io
    import copy
    import re
    import inspect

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

    def _is_demo_cell(cell):
        cm = _comment_lines(cell["src"])
        return cell["is_demo"] or "# 範例 11." in cm or "[2] Code 範例區" in cm

    def _is_tagged_other(cell, own_tag):
        cm = _comment_lines(cell["src"])
        return any(t != own_tag and t in cm for t in ALL_TAGS)

    def _find_demo_cell(pred):
        return _latest_cell(
            cells,
            lambda cell: _is_demo_cell(cell) and pred(cell),
            include_demo=True,
        )

    def _find_work_cell(own_tag, fallback_pred=None):
        c = _latest_cell(
            cells,
            lambda cell: not _is_demo_cell(cell) and own_tag in _comment_lines(cell["src"]),
        )
        if c is not None:
            return c
        if fallback_pred is None:
            return None
        return _latest_cell(
            cells,
            lambda cell: not _is_demo_cell(cell)
            and not _is_tagged_other(cell, own_tag)
            and fallback_pred(cell),
        )

    def _func_def_node(tree, fname):
        for n in ast.walk(tree):
            if isinstance(n, ast.FunctionDef) and n.name == fname:
                return n
        return None

    def _has_call(node, name):
        if node is None:
            return False
        for n in ast.walk(node):
            if isinstance(n, ast.Call):
                if isinstance(n.func, ast.Name) and n.func.id == name:
                    return True
                if isinstance(n.func, ast.Attribute) and n.func.attr == name:
                    return True
        return False

    def _is_recursive(tree, fname):
        fnode = _func_def_node(tree, fname)
        if fnode is None:
            return False
        for stmt in fnode.body:
            if _has_call(stmt, fname):
                return True
        return False

    def _has_ast_type(node, types):
        if node is None:
            return False
        return any(isinstance(n, types) for n in ast.walk(node))

    def _nonempty_lines(out):
        return [ln.strip() for ln in out.splitlines() if ln.strip()]

    def _run_cell_sandbox(tree, pre_ns=None, step_limit=80000):
        buf = io.StringIO()
        steps = [0]

        def _tracer(frame, event, arg):
            if event == "line":
                steps[0] += 1
                if steps[0] > step_limit:
                    raise RuntimeError("程式執行步數超過上限（可能陷入無窮迴圈）")
            return _tracer

        old_stdout = sys.stdout
        old_stdin = sys.stdin
        old_trace = sys.gettrace()
        ns = {"__name__": "__main__"}
        if pre_ns:
            ns.update(copy.deepcopy(pre_ns))
        sys.stdout = buf
        sys.stdin = io.StringIO("")
        try:
            code_obj = compile(copy.deepcopy(tree), "<student>", "exec")
            sys.settrace(_tracer)
            exec(code_obj, ns)
            return True, ns, buf.getvalue(), ""
        except RecursionError:
            return False, {}, buf.getvalue(), "超出遞迴深度上限"
        except Exception as exc:
            return False, {}, buf.getvalue(), f"{type(exc).__name__}: {exc}"
        finally:
            sys.settrace(old_trace)
            sys.stdout = old_stdout
            sys.stdin = old_stdin

    def _call_fn(fn, *args, step_limit=80000, **kwargs):
        buf = io.StringIO()
        steps = [0]

        def _tracer(frame, event, arg):
            if event == "line":
                steps[0] += 1
                if steps[0] > step_limit:
                    raise RuntimeError("函數執行步數超過上限（可能陷入無窮迴圈）")
            return _tracer

        old_stdout = sys.stdout
        old_trace = sys.gettrace()
        sys.stdout = buf
        try:
            sys.settrace(_tracer)
            ret = fn(*args, **kwargs)
            return True, ret, buf.getvalue(), ""
        except RecursionError:
            return False, None, buf.getvalue(), "超出遞迴深度上限"
        except Exception as exc:
            return False, None, buf.getvalue(), f"{type(exc).__name__}: {exc}"
        finally:
            sys.settrace(old_trace)
            sys.stdout = old_stdout

    ALL_TAGS = (
        "# [3] Code 填空題 11.5.1",
        "# [4] Code 練習題 11.5.1",
        "# [5] Code 挑戰題 11.5.1",
        "# [3] Code 填空題 11.5.2",
        "# [4] Code 練習題 11.5.2",
        "# [5] Code 挑戰題 11.5.2",
        "# [3] Code 填空題 11.5.3",
        "# [4] Code 練習題 11.5.3",
        "# [5] Code 挑戰題 11.5.3",
        "# [3] Code 填空題 11.5.4",
        "# [4] Code 練習題 11.5.4",
        "# [5] Code 挑戰題 11.5.4",
        "# [3] Code 填空題 11.5.5",
        "# [4] Code 練習題 11.5.5",
        "# [5] Code 挑戰題 11.5.5",
        "# [3] Code 填空題 11.5.6",
        "# [4] Code 練習題 11.5.6",
        "# [5] Code 挑戰題 11.5.6",
    )

    def _chk_1151_demo():
        c = _find_demo_cell(lambda x: "demo_collect_coins" in x["top_names"])
        if c is None:
            return False, "請執行 11-5-1 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_gcns") == 180:
            return True, "11-5-1 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1151_fill():
        c = _find_work_cell("# [3] Code 填空題 11.5.1", lambda x: "add_mileage" in x["top_names"] and "fare" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-5-1 填空題作答（add_mileage / fare）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("add_mileage")) or ns.get("fare") != 135:
            return False, f"請補齊 global fare 與 extra_fare（{err or ns.get('fare')}）"
        ok2, _r, _o, _e = _call_fn(ns["add_mileage"], 15)
        if ok2 and ns.get("fare") == 150:
            return True, "11-5-1 填空通過！"
        return False, "呼叫 add_mileage(15) 後 fare 應更新為 150"

    def _chk_1151_prac():
        c = _find_work_cell("# [4] Code 練習題 11.5.1", lambda x: "record_clicks" in x["top_names"] and "total_clicks" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-5-1 練習題作答（record_clicks / total_clicks）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("record_clicks")) or "total_clicks" not in ns:
            return False, f"請定義 total_clicks 與 record_clicks(count)（{err or '缺少必要名稱'}）"
        ns["total_clicks"] = 0
        _call_fn(ns["record_clicks"], 5)
        _call_fn(ns["record_clicks"], 3)
        if ns.get("total_clicks") != 8:
            return False, "連續呼叫 record_clicks(5), (3) 後 total_clicks 應為 8"
        ns["total_clicks"] = 0
        _call_fn(ns["record_clicks"], 12)
        _call_fn(ns["record_clicks"], 28)
        if ns.get("total_clicks") == 40:
            return True, "11-5-1 練習通過！"
        return False, "連續呼叫 record_clicks(12), (28) 後 total_clicks 應為 40"

    def _chk_1151_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.5.1", lambda x: "take_damage" in x["top_names"] and "repair_shield" in x["top_names"] and "shield_energy" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-5-1 挑戰題作答（take_damage / repair_shield / shield_energy）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("take_damage")) or not callable(ns.get("repair_shield")):
            return False, f"請定義 take_damage 與 repair_shield（{err or '找不到函數'}）"
        ns["shield_energy"] = 100
        _call_fn(ns["take_damage"], 35)
        if ns.get("shield_energy") != 65:
            return False, "take_damage(35) 後 shield_energy 應為 65"
        _call_fn(ns["take_damage"], 90)
        if ns.get("shield_energy") != 0:
            return False, "take_damage(90) 後 shield_energy 應鎖定在 0（不可為負）"
        _call_fn(ns["repair_shield"], 40)
        if ns.get("shield_energy") != 40:
            return False, "repair_shield(40) 後 shield_energy 應為 40"
        _call_fn(ns["repair_shield"], 80)
        if ns.get("shield_energy") == 100:
            return True, "11-5-1 挑戰通過！"
        return False, "repair_shield(80) 後 shield_energy 應鎖定上限 100"

    def _chk_1152_demo():
        c = _find_demo_cell(lambda x: "demo_evaluate_flight" in x["top_names"])
        if c is None:
            return False, "請執行 11-5-2 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_mftm") == 12.2 and ns.get("demo_barln") == "極速航空":
            return True, "11-5-2 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1152_fill():
        c = _find_work_cell("# [3] Code 填空題 11.5.2", lambda x: "record_jump" in x["top_names"] and "hghs_jmp" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-5-2 填空題作答（record_jump）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("record_jump")) or ns.get("hghs_jmp") != 1.78 or ns.get("champion") != "小華":
            return False, f"請補齊 global champion 與 hghs_jmp = height（{err or ns.get('hghs_jmp')}）"
        _call_fn(ns["record_jump"], "新星", 1.92)
        if ns.get("hghs_jmp") != 1.92 or ns.get("champion") != "新星":
            return False, "record_jump('新星', 1.92) 應更新紀錄與冠軍"
        _call_fn(ns["record_jump"], "路人", 1.50)
        if ns.get("hghs_jmp") == 1.92 and ns.get("champion") == "新星":
            return True, "11-5-2 填空通過！"
        return False, "較低成績不應覆蓋既有最高紀錄"

    def _chk_1152_prac():
        c = _find_work_cell("# [4] Code 練習題 11.5.2", lambda x: "submit_quote" in x["top_names"] and "min_cost" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-5-2 練習題作答（submit_quote / min_cost）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("submit_quote")) or "min_cost" not in ns:
            return False, f"請定義 min_cost 與 submit_quote(cost)（{err or '缺少必要名稱'}）"
        ns["min_cost"] = float("inf")
        for v in (150, 120, 180):
            _call_fn(ns["submit_quote"], v)
        if ns.get("min_cost") != 120:
            return False, "連續報價 150/120/180 後 min_cost 應為 120"
        _call_fn(ns["submit_quote"], 85)
        if ns.get("min_cost") == 85:
            return True, "11-5-2 練習通過！"
        return False, "報價 85 後 min_cost 應更新為 85"

    def _chk_1152_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.5.2", lambda x: "record_temperature" in x["top_names"] and "get_temperature_range" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-5-2 挑戰題作答（record_temperature / get_temperature_range）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("record_temperature")) or not callable(ns.get("get_temperature_range")):
            return False, f"請定義 record_temperature 與 get_temperature_range（{err or '找不到函數'}）"
        ns["max_temp"] = -float("inf")
        ns["min_temp"] = float("inf")
        for t in (22, 31, 18, 25):
            _call_fn(ns["record_temperature"], t)
        ok2, rng, _o, _e = _call_fn(ns["get_temperature_range"])
        if ok2 and ns.get("max_temp") == 31 and ns.get("min_temp") == 18 and rng == 13:
            return True, "11-5-2 挑戰通過！"
        return False, "record_temperature 與 get_temperature_range 計算極值或溫差不符預期"

    def _chk_1153_demo():
        c = _find_demo_cell(lambda x: "demo_inspect_cell" in x["top_names"])
        if c is None:
            return False, "請執行 11-5-3 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("demo_inspect_cell")):
            return False, f"範例執行錯誤：{err}"
        ok1, r1, _o1, _e1 = _call_fn(ns["demo_inspect_cell"], 2, 2)
        ok2, r2, _o2, _e2 = _call_fn(ns["demo_inspect_cell"], 4, 4)
        if ok1 and ok2 and "寶藏" in str(r1) and "越界" in str(r2):
            return True, "11-5-3 範例已執行通過！"
        return False, "範例執行結果不符預期"

    def _chk_1153_fill():
        c = _find_work_cell("# [3] Code 填空題 11.5.3", lambda x: "count_adjacent_walls" in x["top_names"] and "brd115" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-5-3 填空題作答（count_adjacent_walls）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("count_adjacent_walls")) or ns.get("cntr_wlls") != 4:
            return False, f"請補齊 W115 與 '#'（{err or ns.get('cntr_wlls')}）"
        for (r, col), exp in (((0, 0), 2), ((0, 1), 0), ((2, 2), 2)):
            ok2, ret, _o, _e = _call_fn(ns["count_adjacent_walls"], r, col)
            if not ok2 or ret != exp:
                return False, f"count_adjacent_walls({r}, {col}) 應回傳 {exp}"
        return True, "11-5-3 填空通過！"

    def _chk_1153_prac():
        c = _find_work_cell("# [4] Code 練習題 11.5.3", lambda x: "calculate_path_score" in x["top_names"] and "score_grid" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-5-3 練習題作答（calculate_path_score / score_grid）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("calculate_path_score")):
            return False, f"請定義 score_grid 與 calculate_path_score(coords)（{err or '找不到函數'}）"
        for path, exp in (([(0, 0), (1, 1), (2, 2)], 13), ([(0, 1), (0, 2), (1, 2)], 14), ([(2, 1)], 6)):
            ok2, ret, _o, _e = _call_fn(ns["calculate_path_score"], path)
            if not ok2 or ret != exp:
                return False, f"calculate_path_score({path}) 應回傳 {exp}"
        ns["score_grid"] = [[10, 20, 30], [40, 50, 60], [70, 80, 90]]
        ok3, r3, _o3, _e3 = _call_fn(ns["calculate_path_score"], [(0, 0), (1, 1), (2, 2)])
        if not ok3 or r3 != 150:
            return False, "calculate_path_score 必須動態讀取全域 score_grid（不可寫死分數表）"
        return True, "11-5-3 練習通過！"

    def _chk_1153_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.5.3", lambda x: "find_local_peaks" in x["top_names"] and "elevation_map" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-5-3 挑戰題作答（find_local_peaks / elevation_map）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("find_local_peaks")):
            return False, f"請定義 elevation_map 與 find_local_peaks()（{err or '找不到函數'}）"
        ns["elevation_map"] = [[1, 1, 1, 1], [1, 9, 2, 1], [1, 2, 8, 1], [1, 1, 1, 1]]
        for k in ("H", "W"):
            if k in ns and isinstance(ns[k], int):
                ns[k] = 4
        ok1, r1, _o1, _e1 = _call_fn(ns["find_local_peaks"])
        if not ok1 or not isinstance(r1, (list, set)) or set(r1) != {(1, 1), (2, 2)}:
            return False, f"測試地圖之局部山峰應為 {{(1,1), (2,2)}}（目前：{r1 if ok1 else _e1}）"
        ns["elevation_map"] = [[5] * 4 for _ in range(4)]
        ok2, r2, _o2, _e2 = _call_fn(ns["find_local_peaks"])
        if ok2 and list(r2) == []:
            return True, "11-5-3 挑戰通過！"
        return False, "全平坦地圖應無局部山峰（回傳 []）"

    def _chk_1154_demo():
        c = _find_demo_cell(lambda x: "demo_test_in_place" in x["top_names"] and "demo_test_wrong_rebind" in x["top_names"])
        if c is None:
            return False, "請執行 11-5-4 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_rl115") == [99, 20, 30]:
            return True, "11-5-4 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1154_fill():
        c = _find_work_cell("# [3] Code 填空題 11.5.4", lambda x: "add_job" in x["top_names"] and "clear_all_jobs" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-5-4 填空題作答（add_job / clear_all_jobs）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("add_job")) or not callable(ns.get("clear_all_jobs")) or ns.get("prnt_q") != []:
            return False, f"請補齊 append 與 clear（{err or ns.get('prnt_q')}）"
        oid = id(ns["prnt_q"])
        _call_fn(ns["add_job"], "X")
        if ns["prnt_q"] != ["X"] or id(ns["prnt_q"]) != oid:
            return False, "add_job 應原處加入元素且 id 不變"
        _call_fn(ns["clear_all_jobs"])
        if ns["prnt_q"] == [] and id(ns["prnt_q"]) == oid:
            return True, "11-5-4 填空通過！"
        return False, "clear_all_jobs 應原處清空串列且 id 不變"

    def _chk_1154_prac():
        c = _find_work_cell("# [4] Code 練習題 11.5.4", lambda x: "add_item" in x["top_names"] and "remove_first_item" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-5-4 練習題作答（add_item / remove_first_item）"
        if _has_ast_type(c["tree"], ast.Global):
            return False, "本題不應使用 global 關鍵字（可變物件免 global 原處修改）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("add_item")) or not callable(ns.get("remove_first_item")) or not isinstance(ns.get("cart"), list):
            return False, f"請定義 cart、add_item 與 remove_first_item（{err or '缺少必要名稱'}）"
        ns["cart"].clear()
        _call_fn(ns["add_item"], "筆記本")
        _call_fn(ns["add_item"], "鋼筆")
        ok1, r1, _o1, _e1 = _call_fn(ns["remove_first_item"])
        ok2, r2, _o2, _e2 = _call_fn(ns["remove_first_item"])
        ok3, r3, _o3, _e3 = _call_fn(ns["remove_first_item"])
        if ok1 and ok2 and ok3 and r1 == "筆記本" and r2 == "鋼筆" and r3 is None and ns["cart"] == []:
            return True, "11-5-4 練習通過！"
        return False, "add_item / remove_first_item 動作或空車回傳 None 不符預期"

    def _chk_1154_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.5.4", lambda x: "update_grade" in x["top_names"] and "calculate_class_average" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-5-4 挑戰題作答（update_grade / calculate_class_average）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("update_grade")) or not callable(ns.get("calculate_class_average")) or not isinstance(ns.get("grade_book"), dict):
            return False, f"請定義 grade_book、update_grade 與 calculate_class_average（{err or '缺少必要名稱'}）"
        ns["grade_book"].clear()
        _call_fn(ns["update_grade"], "A", 80)
        _call_fn(ns["update_grade"], "B", 90)
        _call_fn(ns["update_grade"], "C", 100)
        ok1, avg1, _o1, _e1 = _call_fn(ns["calculate_class_average"])
        _call_fn(ns["update_grade"], "A", 85)
        ok2, avg2, _o2, _e2 = _call_fn(ns["calculate_class_average"])
        if ok1 and ok2 and ns["grade_book"] == {"A": 85, "B": 90, "C": 100} and abs(avg1 - 90.0) < 1e-6 and abs(avg2 - 91.7) < 0.11:
            return True, "11-5-4 挑戰通過！"
        return False, "grade_book 更新或全班平均計算不符預期"

    def _chk_1155_demo():
        c = _find_demo_cell(lambda x: "demo_solve_polluted" in x["top_names"] and "demo_solve_safe" in x["top_names"])
        if c is None:
            return False, "請執行 11-5-5 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_ans20") == 70:
            ok2, r2, _o, _e = _call_fn(ns["demo_solve_safe"], [5, 5])
            if ok2 and r2 == 10:
                return True, "11-5-5 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1155_fill():
        c = _find_work_cell("# [3] Code 填空題 11.5.5", lambda x: "process_daily_batch" in x["top_names"] and "vis_log" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-5-5 填空題作答（process_daily_batch）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("process_daily_batch")) or ns.get("count1") != 2 or ns.get("count2") != 1:
            return False, f"請在 process_daily_batch 開頭呼叫 vis_log.clear()（{err or ns.get('count2')}）"
        ok1, c1, _o1, _e1 = _call_fn(ns["process_daily_batch"], ["X", "Y", "Z"])
        ok2, c2, _o2, _e2 = _call_fn(ns["process_daily_batch"], ["W"])
        if ok1 and ok2 and c1 == 3 and c2 == 1 and ns.get("vis_log") == ["W"]:
            return True, "11-5-5 填空通過！"
        return False, "process_daily_batch 跨批次執行未清空舊資料"

    def _chk_1155_prac():
        c = _find_work_cell("# [4] Code 練習題 11.5.5", lambda x: "count_letter" in x["top_names"] and "char_count" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-5-5 練習題作答（count_letter / char_count）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("count_letter")):
            return False, f"請定義 char_count 與 count_letter(target_str, search_char)（{err or '找不到函數'}）"
        ok1, r1, _o1, _e1 = _call_fn(ns["count_letter"], "banana", "a")
        ok2, r2, _o2, _e2 = _call_fn(ns["count_letter"], "apple", "p")
        ok3, r3, _o3, _e3 = _call_fn(ns["count_letter"], "xyz", "a")
        if ok1 and ok2 and ok3 and r1 == 3 and r2 == 2 and r3 == 0:
            return True, "11-5-5 練習通過！"
        return False, "count_letter 跨呼叫未將 char_count 歸零重置"

    def _chk_1155_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.5.5", lambda x: "even_sum" in x["top_names"] and sum(1 for n in ast.walk(x["tree"]) if isinstance(n, ast.FunctionDef)) >= 2)
        if c is None:
            return False, "尚未找到 11-5-5 挑戰題作答（需定義 even_sum 以及污染版／安全版兩支函數）"
        ok, ns, out, err = _run_cell_sandbox(c["tree"])
        if not ok:
            return False, f"程式執行錯誤：{err}"
        fns = [v for k, v in ns.items() if callable(v) and not k.startswith("__")]
        if len(fns) < 2:
            return False, "請同時定義「未清空污染版」與「安全防禦版」兩個函數"
        has_safe = False
        has_polluted = False
        for fn in fns:
            ns["even_sum"] = 0
            ok1, r1, _o1, _e1 = _call_fn(fn, [2, 4, 6])
            ok2, r2, _o2, _e2 = _call_fn(fn, [1, 3, 5])
            ok3, r3, _o3, _e3 = _call_fn(fn, [10, 20])
            if ok1 and ok2 and ok3:
                if r1 == 12 and r2 == 0 and r3 == 30:
                    has_safe = True
                elif r1 == 12 and r2 == 12 and r3 == 42:
                    has_polluted = True
        if has_safe and has_polluted and "12" in out and "30" in out:
            return True, "11-5-5 挑戰通過！"
        return False, "請確認包含污染版（12, 12, 42）與安全版（12, 0, 30）並在主程式印出對比結果"

    def _chk_1156_demo():
        c = _find_demo_cell(lambda x: "demo_reset_state" in x["top_names"] and "demo_process_testcase" in x["top_names"])
        if c is None:
            return False, "請執行 11-5-6 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_maxsc") == 59 and ns.get("demo_ps115") == []:
            return True, "11-5-6 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1156_fill():
        c = _find_work_cell("# [3] Code 填空題 11.5.6", lambda x: "reset_contest" in x["top_names"] and "solve_case" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-5-6 填空題作答（reset_contest / solve_case）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("solve_case")) or ns.get("ans1") != (9, 3) or ns.get("ans2") != (0, 0):
            return False, f"請補齊 0、0 與 reset_contest()（{err or ns.get('ans2')}）"
        ok1, r1, _o1, _e1 = _call_fn(ns["solve_case"], [7, 9])
        ok2, r2, _o2, _e2 = _call_fn(ns["solve_case"], [4, 8])
        if ok1 and ok2 and r1 == (16, 2) and r2 == (0, 0):
            return True, "11-5-6 填空通過！"
        return False, "solve_case 跨測資呼叫未正確重置"

    def _chk_1156_prac():
        c = _find_work_cell("# [4] Code 練習題 11.5.6", lambda x: "reset_day" in x["top_names"] and "analyze_day" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-5-6 練習題作答（reset_day / analyze_day）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("reset_day")) or not callable(ns.get("analyze_day")):
            return False, f"請定義 reset_day() 與 analyze_day(temperatures)（{err or '找不到函數'}）"
        ok1, r1, _o1, _e1 = _call_fn(ns["analyze_day"], [20, 28, 18, 31, 25])
        ok2, r2, _o2, _e2 = _call_fn(ns["analyze_day"], [15, 17, 16, 15])
        ok3, r3, _o3, _e3 = _call_fn(ns["analyze_day"], [10])
        if ok1 and ok2 and ok3 and r1 == 13 and r2 == 2 and r3 == 0:
            return True, "11-5-6 練習通過！"
        return False, "analyze_day 溫差計算或跨天重置不正確"

    def _chk_1156_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.5.6", lambda x: "init_testcase" in x["top_names"] and "record_score" in x["top_names"] and "finalize_report" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-5-6 挑戰題作答（init_testcase / record_score / finalize_report）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not all(callable(ns.get(k)) for k in ("init_testcase", "record_score", "finalize_report")):
            return False, f"請實作 init_testcase、record_score、finalize_report（{err or '找不到函數'}）"
        _call_fn(ns["init_testcase"])
        _call_fn(ns["record_score"], "A", 80)
        _call_fn(ns["record_score"], "B", 100)
        ok1, r1, _o1, _e1 = _call_fn(ns["finalize_report"])
        _call_fn(ns["init_testcase"])
        _call_fn(ns["record_score"], "C", 60)
        ok2, r2, _o2, _e2 = _call_fn(ns["finalize_report"])
        s1, s2 = str(r1), str(r2)
        if ok1 and ok2 and "B" in s1 and "90" in s1 and "C" in s2 and "60" in s2 and "B" not in s2:
            return True, "11-5-6 挑戰通過！"
        return False, "連續兩場比賽結算時應互相獨立且正確回傳冠軍與平均分"

    test_cases = [
        ("11-5-1", "範例題", "global 改寫範例 demo_collect_coins", 5, _chk_1151_demo, "請執行 11-5-1 範例格", ("demo_gcns",)),
        ("11-5-1", "填空題", "跳表系統 add_mileage 與 global fare", 5, _chk_1151_fill, "填入 global 與 extra_fare", ("fare",)),
        ("11-5-1", "練習題", "全域點擊 record_clicks", 5, _chk_1151_prac, "以 global total_clicks 累加", ("total_clicks",)),
        ("11-5-1", "挑戰題", "防護罩 take_damage / repair_shield", 5, _chk_1151_chal, "護盾能量鎖定在 0～100", ("shield_energy",)),
        ("11-5-2", "範例題", "全域最佳解 demo_evaluate_flight", 4, _chk_1152_demo, "請執行 11-5-2 範例格", ("demo_mftm",)),
        ("11-5-2", "填空題", "跳高冠軍 record_jump", 4, _chk_1152_fill, "填入 champion 與 height", ("hghs_jmp",)),
        ("11-5-2", "練習題", "最低報價 submit_quote", 4, _chk_1152_prac, "更新全域 min_cost", ("min_cost",)),
        ("11-5-2", "挑戰題", "極端氣溫監控 record_temperature", 4, _chk_1152_chal, "維護 max_temp/min_temp 與溫差", ("max_temp",)),
        ("11-5-3", "範例題", "全域網格唯讀 demo_inspect_cell", 4, _chk_1153_demo, "請執行 11-5-3 範例格", ("demo_inspect_cell",)),
        ("11-5-3", "填空題", "障礙物計數 count_adjacent_walls", 4, _chk_1153_fill, "填入 W115 與 '#'", ("cntr_wlls",)),
        ("11-5-3", "練習題", "全域路徑總分 calculate_path_score", 4, _chk_1153_prac, "讀取全域 score_grid 累加", ("calculate_path_score",)),
        ("11-5-3", "挑戰題", "局部山峰探測 find_local_peaks", 4, _chk_1153_chal, "找出嚴格大於四鄰居的格子", ("find_local_peaks",)),
        ("11-5-4", "範例題", "原處修改 vs 重新綁定範例", 4, _chk_1154_demo, "請執行 11-5-4 範例格", ("demo_rl115",)),
        ("11-5-4", "填空題", "免 global 佇列 add_job / clear_all_jobs", 4, _chk_1154_fill, "填入 append 與 clear", ("prnt_q",)),
        ("11-5-4", "練習題", "全域購物車 add_item / remove_first_item", 4, _chk_1154_prac, "免 global 操作全域 cart", ("cart",)),
        ("11-5-4", "挑戰題", "全域成績字典 update_grade / 平均", 4, _chk_1154_chal, "更新 grade_book 並算平均", ("grade_book",)),
        ("11-5-5", "範例題", "跨測資污染與防禦對照範例", 4, _chk_1155_demo, "請執行 11-5-5 範例格", ("demo_ans20",)),
        ("11-5-5", "填空題", "跨日訪客清空 process_daily_batch", 4, _chk_1155_fill, "填入 clear 清空 vis_log", ("count2",)),
        ("11-5-5", "練習題", "字元統計歸零 count_letter", 4, _chk_1155_prac, "每次統計前重置 char_count = 0", ("char_count",)),
        ("11-5-5", "挑戰題", "OJ 偶數和污染 vs 安全對比", 4, _chk_1155_chal, "實作污染版與安全版對比 3 組測資", ("even_sum",)),
        ("11-5-6", "範例題", "APCS 黃金重置模板範例", 4, _chk_1156_demo, "請執行 11-5-6 範例格", ("demo_maxsc",)),
        ("11-5-6", "填空題", "重置框架 reset_contest / solve_case", 4, _chk_1156_fill, "填入 0、0 與 reset_contest", ("ans2",)),
        ("11-5-6", "練習題", "最大溫差分析 reset_day / analyze_day", 4, _chk_1156_prac, "開頭呼叫 reset_day() 後算溫差", ("analyze_day",)),
        ("11-5-6", "挑戰題", "多筆測資競技架構 init_testcase", 4, _chk_1156_chal, "實作 init/record/finalize 三函數", ("finalize_report",)),
    ]

    pass_count = 0
    item_results = []
    item_outputs = []

    for uid, qtype, name, pts, fn, hint, watch in test_cases:
        ok, msg = fn()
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通全域變數準則與跨測資重置防禦，考場零 WA！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，全域狀態管理觀念清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 11-5：全域變數在 APCS 競賽中的使用準則與除錯防禦 —— 自動評分報告")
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
        "unit": "11-5",
        "unit_title": "全域變數在 APCS 競賽中的使用準則與除錯防禦",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_11_5.py",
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
auto_grade_unit_11_5()

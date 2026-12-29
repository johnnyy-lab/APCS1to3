# ==============================================================================
# 🧪 《PythAPCS123》單元 11-1：函數定義（def）、呼叫流程與參數傳入基礎 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_11_1.py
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
NOTEBOOK_FILE = "PythAPCS123_11-1_function_definition_and_call_process.ipynb"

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



def auto_grade_unit_11_1(env=None):
    import io
    import copy
    import re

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

    def _has_call(tree, name):
        for n in ast.walk(tree):
            if isinstance(n, ast.Call):
                if isinstance(n.func, ast.Name) and n.func.id == name:
                    return True
                if isinstance(n.func, ast.Attribute) and n.func.attr == name:
                    return True
        return False

    def _nonempty_lines(out):
        return [ln.strip() for ln in out.splitlines() if ln.strip()]

    def _run_cell_sandbox(tree, step_limit=50000):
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

    def _call_fn(fn, *args, step_limit=50000, **kwargs):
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
        "# 填空題 11.1.1：",
        "# 練習題 11.1.1：",
        "# 挑戰題 11.1.1：",
        "# 填空題 11.1.2：",
        "# 練習題 11.1.2：",
        "# 挑戰題 11.1.2：",
        "# 填空題 11.1.3：",
        "# 練習題 11.1.3：",
        "# 挑戰題 11.1.3：",
        "# 填空題 11.1.4：",
        "# 練習題 11.1.4：",
        "# 挑戰題 11.1.4：",
        "# 填空題 11.1.5：",
        "# 練習題 11.1.5：",
        "# 挑戰題 11.1.5：",
        "# 填空題 11.1.6：",
        "# 練習題 11.1.6：",
        "# 挑戰題 11.1.6：",
    )

    def _chk_1111_demo():
        c = _find_demo_cell(lambda x: "print_separator" in x["top_names"])
        if c is None:
            return False, "請執行 11-1-1 範例格"
        ok, _ns, out, err = _run_cell_sandbox(c["tree"])
        if ok and ("=" * 30) in out and "系統狀態" in out:
            return True, "11-1-1 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err or '缺少分隔線或狀態輸出'}）"

    def _chk_1111_fill():
        c = _find_work_cell("# 填空題 11.1.1：", lambda x: "print_banner" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-1-1 填空題作答（print_banner）"
        ok, ns, out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("print_banner")):
            return False, f"請正確定義 def print_banner():（{err or '找不到函數'}）"
        if out.count("APCS 競技程式系統") < 2:
            return False, "請在主程式呼叫 print_banner() 至少兩次"
        ok2, _ret, out2, err2 = _call_fn(ns["print_banner"])
        if ok2 and ("#" * 25) in out2 and "APCS 競技程式系統" in out2:
            return True, "11-1-1 填空通過！"
        return False, f"呼叫 print_banner() 輸出不符預期（{err2}）"

    def _chk_1111_prac():
        c = _find_work_cell("# 練習題 11.1.1：", lambda x: "print_game_summary" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-1-1 練習題作答（print_game_summary）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("print_game_summary")):
            return False, f"請定義 print_game_summary()（{err or '找不到函數'}）"
        ok2, ret, out2, err2 = _call_fn(ns["print_game_summary"])
        exp = ["-" * 20, "[GAME OVER]", "-" * 20]
        if ok2 and ret is None and _nonempty_lines(out2) == exp:
            return True, "11-1-1 練習通過！"
        return False, f"呼叫 print_game_summary() 應印出 {exp!r} 且無 return（目前：{_nonempty_lines(out2) if ok2 else err2}）"

    def _chk_1111_chal():
        c = _find_work_cell("# 挑戰題 11.1.1：", lambda x: "log_start" in x["top_names"] and "log_finish" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-1-1 挑戰題作答（log_start / log_finish）"
        ok, ns, out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("log_start")) or not callable(ns.get("log_finish")):
            return False, f"請定義 log_start() 與 log_finish()（{err or '找不到函數'}）"
        ok1, _r1, o1, _e1 = _call_fn(ns["log_start"])
        ok2, _r2, o2, _e2 = _call_fn(ns["log_finish"])
        if ok1 and ok2 and ">>> 開始執行演算法運算 >>>" in o1 and "<<< 演算法運算成功結束 <<<" in o2 and ">>> 開始執行演算法運算 >>>" in out and "<<< 演算法運算成功結束 <<<" in out:
            return True, "11-1-1 挑戰通過！"
        return False, "log_start() 或 log_finish() 輸出或主程式呼叫不符預期"

    def _chk_1112_demo():
        c = _find_demo_cell(lambda x: "display_scoreboard" in x["top_names"])
        if c is None:
            return False, "請執行 11-1-2 範例格"
        ok, _ns, out, err = _run_cell_sandbox(c["tree"])
        if ok and "最高分紀錄：100" in out:
            return True, "11-1-2 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1112_fill():
        c = _find_work_cell("# 填空題 11.1.2：", lambda x: "ssalrt" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-1-2 填空題作答（ssalrt）"
        ok, ns, out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("ssalrt")):
            return False, f"請補上 def ssalrt(): 與括號呼叫 ssalrt()（{err or '找不到函數'}）"
        if "[WARNING]" not in out:
            return False, "請在主程式加上括號呼叫 ssalrt()"
        ok2, _r, o2, err2 = _call_fn(ns["ssalrt"])
        if ok2 and "[WARNING]" in o2 and "[INFO]" in o2:
            return True, "11-1-2 填空通過！"
        return False, f"呼叫 ssalrt() 輸出不符預期（{err2}）"

    def _chk_1112_prac():
        c = _find_work_cell("# 練習題 11.1.2：", lambda x: "show_exam_tips" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-1-2 練習題作答（show_exam_tips）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("show_exam_tips")):
            return False, f"請定義 show_exam_tips()（{err or '找不到函數'}）"
        ok2, _r, o2, err2 = _call_fn(ns["show_exam_tips"])
        lines = _nonempty_lines(o2)
        if ok2 and len(lines) == 3 and "技巧 1" in lines[0] and "技巧 2" in lines[1] and "技巧 3" in lines[2]:
            return True, "11-1-2 練習通過！"
        return False, f"呼叫 show_exam_tips() 應印出技巧 1～3 共三行（目前：{lines if ok2 else err2}）"

    def _chk_1112_chal():
        c = _find_work_cell("# 挑戰題 11.1.2：", lambda x: "check_server_status" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-1-2 挑戰題作答（check_server_status）"
        ok, ns, out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("check_server_status")):
            return False, f"請定義 check_server_status()（{err or '找不到函數'}）"
        if out.count("NORMAL") < 2:
            return False, "請在主程式連續呼叫 check_server_status() 兩次"
        ok2, _r, o2, err2 = _call_fn(ns["check_server_status"])
        if ok2 and "NORMAL" in o2 and "24%" in o2:
            return True, "11-1-2 挑戰通過！"
        return False, f"呼叫 check_server_status() 應印出 NORMAL 與 24%（{err2}）"

    def _chk_1113_demo():
        c = _find_demo_cell(lambda x: "process_data" in x["top_names"])
        if c is None:
            return False, "請執行 11-1-3 範例格"
        ok, _ns, out, err = _run_cell_sandbox(c["tree"])
        if ok and "第 1 步" in out and "第 3 步" in out and "第 5 步" in out:
            return True, "11-1-3 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1113_fill():
        c = _find_work_cell("# 填空題 11.1.3：", lambda x: "trigger_alarm" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-1-3 填空題作答（trigger_alarm）"
        ok, ns, out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("trigger_alarm")):
            return False, f"請先定義 trigger_alarm() 再呼叫（{err or '找不到函數'}）"
        if "警報系統啟動" not in out:
            return False, "請在定義完成後呼叫 trigger_alarm()"
        ok2, _r, o2, err2 = _call_fn(ns["trigger_alarm"])
        if ok2 and "警報系統啟動" in o2:
            return True, "11-1-3 填空通過！"
        return False, f"呼叫 trigger_alarm() 輸出不符預期（{err2}）"

    def _chk_1113_prac():
        c = _find_work_cell("# 練習題 11.1.3：", lambda x: "step_one" in x["top_names"] and "step_two" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-1-3 練習題作答（step_one / step_two）"
        ok, ns, out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("step_one")) or not callable(ns.get("step_two")):
            return False, f"請定義 step_one() 與 step_two()（{err or '找不到函數'}）"
        ok1, _r1, o1, _e1 = _call_fn(ns["step_one"])
        ok2, _r2, o2, _e2 = _call_fn(ns["step_two"])
        if not (ok1 and ok2 and "步驟一" in o1 and "步驟二" in o2):
            return False, "step_one() 或 step_two() 輸出內容不符預期"
        p0 = out.find("開始執行")
        p1 = out.find("步驟一")
        p2 = out.find("步驟二")
        p3 = out.find("全部執行完畢")
        if 0 <= p0 < p1 < p2 < p3:
            return True, "11-1-3 練習通過！"
        return False, "主程式輸出時序應依序為：開始執行 -> 步驟一 -> 步驟二 -> 全部執行完畢"

    def _chk_1113_chal():
        c = _find_work_cell("# 挑戰題 11.1.3：", lambda x: "sub_task" in x["top_names"] and "main_task" in x["top_names"] and "exct_log" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-1-3 挑戰題作答（sub_task / main_task / exct_log）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("sub_task")) or not callable(ns.get("main_task")) or not isinstance(ns.get("exct_log"), list):
            return False, f"請定義 sub_task()、main_task() 與 exct_log（{err or '缺少必要名稱'}）"
        exp = ["main_task start", "sub_task executed", "main_task end"]
        if ns["exct_log"] != exp:
            return False, f"原格執行後 exct_log 應為 {exp!r}（目前：{ns['exct_log']!r}）"
        ns["exct_log"].clear()
        ok_s, _rs, _os, err_s = _call_fn(ns["sub_task"])
        if not ok_s or ns["exct_log"] != ["sub_task executed"]:
            return False, f"單獨呼叫 sub_task() 應記錄 ['sub_task executed']（目前：{ns['exct_log'] if ok_s else err_s}）"
        orig_sub = ns["sub_task"]
        sub_called = [0]
        def _spy_sub():
            sub_called[0] += 1
            return orig_sub()
        ns["sub_task"] = _spy_sub
        ns["exct_log"].clear()
        try:
            ok2, _r, _o, err2 = _call_fn(ns["main_task"])
        finally:
            ns["sub_task"] = orig_sub
        if ok2 and sub_called[0] >= 1 and ns["exct_log"] == exp:
            return True, "11-1-3 挑戰通過！"
        return False, f"main_task() 應實際呼叫 sub_task() 並依序記錄 {exp!r}（sub_called={sub_called[0]}, log={ns['exct_log'] if ok2 else err2}）"

    def _chk_1114_demo():
        c = _find_demo_cell(lambda x: "print_horizontal_bar" in x["top_names"])
        if c is None:
            return False, "請執行 11-1-4 範例格"
        ok, _ns, out, err = _run_cell_sandbox(c["tree"])
        if ok and "+=====+" in out and ("+" + "=" * 20 + "+") in out:
            return True, "11-1-4 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1114_fill():
        c = _find_work_cell("# 填空題 11.1.4：", lambda x: "print_countdown" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-1-4 填空題作答（print_countdown）"
        ok, ns, out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("print_countdown")):
            return False, f"請定義 print_countdown(n) 並傳入 3 呼叫（{err or '找不到函數'}）"
        if "倒數 3 秒" not in out or "發射" not in out:
            return False, "原格執行輸出應含倒數 3 秒與發射"
        ok1, _r1, o1, _e1 = _call_fn(ns["print_countdown"], 2)
        ok2, _r2, o2, _e2 = _call_fn(ns["print_countdown"], 4)
        p1_2, p1_1, p1_end = o1.find("2"), o1.find("1"), o1.find("發射")
        p2_4, p2_3, p2_2, p2_1, p2_end = o2.find("4"), o2.find("3"), o2.find("2"), o2.find("1"), o2.find("發射")
        if ok1 and ok2 and 0 <= p1_2 < p1_1 < p1_end and "3" not in o1 and 0 <= p2_4 < p2_3 < p2_2 < p2_1 < p2_end:
            return True, "11-1-4 填空通過！"
        return False, "單獨呼叫 print_countdown(2) / (4) 應由大到小倒數至 1 再印發射"

    def _chk_1114_prac():
        c = _find_work_cell("# 練習題 11.1.4：", lambda x: "print_greeting_card" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-1-4 練習題作答（print_greeting_card）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("print_greeting_card")):
            return False, f"請定義 print_greeting_card(user_name)（{err or '找不到函數'}）"
        ok1, _r1, o1, _e1 = _call_fn(ns["print_greeting_card"], "小華")
        ok2, _r2, o2, _e2 = _call_fn(ns["print_greeting_card"], "小美")
        if ok1 and ok2 and "親愛的" in o1 and "小華" in o1 and "APCS" in o1 and "小美" in o2 and "小華" not in o2:
            return True, "11-1-4 練習通過！"
        return False, "呼叫 print_greeting_card 傳入不同名字時輸出不正確"

    def _chk_1114_chal():
        c = _find_work_cell("# 挑戰題 11.1.4：", lambda x: "draw_square" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-1-4 挑戰題作答（draw_square）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("draw_square")):
            return False, f"請定義 draw_square(side_length)（{err or '找不到函數'}）"
        for k in (3, 5, 1):
            ok2, _r, o2, err2 = _call_fn(ns["draw_square"], k)
            if not ok2 or _nonempty_lines(o2) != ["*" * k] * k:
                return False, f"draw_square({k}) 應印出 {k} 行每行 {k} 個星號（{err2 or _nonempty_lines(o2)}）"
        return True, "11-1-4 挑戰通過！"

    def _chk_1115_demo():
        c = _find_demo_cell(lambda x: "print_student_record" in x["top_names"])
        if c is None:
            return False, "請執行 11-1-5 範例格"
        ok, _ns, out, err = _run_cell_sandbox(c["tree"])
        if ok and "王小明" in out and "0101" in out:
            return True, "11-1-5 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1115_fill():
        c = _find_work_cell("# 填空題 11.1.5：", lambda x: "print_polygon_perimeter" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-1-5 填空題作答（print_polygon_perimeter）"
        ok, ns, out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("print_polygon_perimeter")):
            return False, f"請呼叫 print_polygon_perimeter 並傳入正六邊形、6、15（{err or '找不到函數'}）"
        if "正六邊形" not in out or "90" not in out:
            return False, "原格執行輸出應含「正六邊形」與總周長 90"
        ok2, _r, o2, err2 = _call_fn(ns["print_polygon_perimeter"], "正方形", 4, 10)
        if ok2 and "正方形" in o2 and "40" in o2:
            return True, "11-1-5 填空通過！"
        return False, f"單獨呼叫 print_polygon_perimeter('正方形', 4, 10) 結果不符（{err2}）"

    def _chk_1115_prac():
        c = _find_work_cell("# 練習題 11.1.5：", lambda x: "announce_move" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-1-5 練習題作答（announce_move）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("announce_move")):
            return False, f"請定義 announce_move(player, current_x, current_y, dx, dy)（{err or '找不到函數'}）"
        ok1, _r1, o1, _e1 = _call_fn(ns["announce_move"], "戰士", 10, 20, 5, -3)
        ok2, _r2, o2, _e2 = _call_fn(ns["announce_move"], "法師", 0, 0, -4, 7)
        if ok1 and ok2 and "戰士" in o1 and "(10, 20)" in o1 and "(15, 17)" in o1 and "法師" in o2 and "(0, 0)" in o2 and "(-4, 7)" in o2:
            return True, "11-1-5 練習通過！"
        return False, "呼叫 announce_move 計算或輸出新座標不符預期"

    def _chk_1115_chal():
        c = _find_work_cell("# 挑戰題 11.1.5：", lambda x: "print_cuboid_volume" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-1-5 挑戰題作答（print_cuboid_volume）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("print_cuboid_volume")):
            return False, f"請定義 print_cuboid_volume(length, width, height)（{err or '找不到函數'}）"
        ok1, _r1, o1, _e1 = _call_fn(ns["print_cuboid_volume"], 5, 4, 3)
        ok2, _r2, o2, _e2 = _call_fn(ns["print_cuboid_volume"], 2, 3, 7)
        if ok1 and ok2 and "60" in o1 and "42" in o2 and "60" not in o2:
            return True, "11-1-5 挑戰通過！"
        return False, "呼叫 print_cuboid_volume 計算體積結果不符預期"

    def _chk_1116_demo():
        c = _find_demo_cell(lambda x: "demo_greet_action" in x["top_names"])
        if c is None:
            return False, "請執行 11-1-6 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and "demo_o111" in ns and ns.get("demo_o111") is None:
            return True, "11-1-6 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1116_fill():
        c = _find_work_cell("# 填空題 11.1.6：", lambda x: "mark_completed" in x["top_names"] and "stts111" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-1-6 填空題作答（mark_completed / stts111）"
        ok, ns, out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("mark_completed")) or "stts111" not in ns:
            return False, f"請保留 mark_completed 與 stts111 並填入 None（{err or '缺少必要名稱'}）"
        ok2, ret, _o2, _e2 = _call_fn(ns["mark_completed"])
        if ok2 and ns["stts111"] is None and ret is None and "必定為 None" in out:
            return True, "11-1-6 填空通過！"
        return False, "請確認 stts111 is None 條件成立且 mark_completed() 無 return"

    def _chk_1116_prac():
        c = _find_work_cell("# 練習題 11.1.6：", lambda x: "log_event" in x["top_names"] and "log_res" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-1-6 練習題作答（log_event / log_res）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("log_event")) or "log_res" not in ns or ns["log_res"] is not None:
            return False, f"請定義無 return 的 log_event 並以 log_res 接收 None（{err or '檢查失敗'}）"
        ok2, ret, o2, err2 = _call_fn(ns["log_event"], "測試事件")
        if ok2 and ret is None and "[LOG]" in o2 and "測試事件" in o2:
            return True, "11-1-6 練習通過！"
        return False, f"呼叫 log_event('測試事件') 應印出 [LOG] 與事件名稱且回傳 None（{err2}）"

    def _chk_1116_chal():
        c = _find_work_cell("# 挑戰題 11.1.6：", lambda x: "action_a" in x["top_names"] and "action_b" in x["top_names"] and "results" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-1-6 挑戰題作答（action_a / action_b / results）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("action_a")) or not callable(ns.get("action_b")):
            return False, f"請定義 action_a() 與 action_b()（{err or '找不到函數'}）"
        if ns.get("results") != [None, None]:
            return False, f"results 應為 [None, None]（目前：{ns.get('results')!r}）"
        ok1, r1, o1, _e1 = _call_fn(ns["action_a"])
        ok2, r2, o2, _e2 = _call_fn(ns["action_b"])
        if ok1 and ok2 and r1 is None and r2 is None and o1.strip() and o2.strip():
            return True, "11-1-6 挑戰通過！"
        return False, "action_a() 與 action_b() 皆應印出文字且無 return（回傳 None）"

    test_cases = [
        ("11-1-1", "範例題", "體驗函數封裝 print_separator", 5, _chk_1111_demo, "請執行 11-1-1 範例格", ("print_separator",)),
        ("11-1-1", "填空題", "定義並呼叫 print_banner()", 5, _chk_1111_fill, "填入 def 與 print_banner", ("print_banner",)),
        ("11-1-1", "練習題", "競技結尾橫幅 print_game_summary()", 5, _chk_1111_prac, "印出 20 個 - 與 [GAME OVER]", ("print_game_summary",)),
        ("11-1-1", "挑戰題", "多階層日誌 log_start 與 log_finish", 5, _chk_1111_chal, "定義並呼叫兩日誌函數", ("log_start",)),
        ("11-1-2", "範例題", "函數命名與呼叫 display_scoreboard", 4, _chk_1112_demo, "請執行 11-1-2 範例格", ("display_scoreboard",)),
        ("11-1-2", "填空題", "修正 def 與括號呼叫 ssalrt()", 4, _chk_1112_fill, "填入 def 與括號 ()", ("ssalrt",)),
        ("11-1-2", "練習題", "考前提醒函數 show_exam_tips()", 4, _chk_1112_prac, "依序印出技巧 1～3", ("show_exam_tips",)),
        ("11-1-2", "挑戰題", "伺服器狀態 check_server_status()", 4, _chk_1112_chal, "印出 NORMAL 與 24% 並呼叫兩次", ("check_server_status",)),
        ("11-1-3", "範例題", "定義期與呼叫期追蹤 process_data", 4, _chk_1113_demo, "請執行 11-1-3 範例格", ("process_data",)),
        ("11-1-3", "填空題", "先定義後呼叫 trigger_alarm()", 4, _chk_1113_fill, "在 def 之後呼叫 trigger_alarm()", ("trigger_alarm",)),
        ("11-1-3", "練習題", "多函數時序 step_one 與 step_two", 4, _chk_1113_prac, "依序印出開始、步驟一、步驟二、完畢", ("step_one",)),
        ("11-1-3", "挑戰題", "巢狀時序 exct_log 記錄", 4, _chk_1113_chal, "由 main_task 呼叫 sub_task 記錄 exct_log", ("exct_log",)),
        ("11-1-4", "範例題", "單一參數 print_horizontal_bar", 4, _chk_1114_demo, "請執行 11-1-4 範例格", ("print_horizontal_bar",)),
        ("11-1-4", "填空題", "倒數計時 print_countdown(n)", 4, _chk_1114_fill, "填入參數 n 與引數 3", ("print_countdown",)),
        ("11-1-4", "練習題", "問候卡片 print_greeting_card", 4, _chk_1114_prac, "接收 user_name 並印出兩行問候", ("print_greeting_card",)),
        ("11-1-4", "挑戰題", "正方形產生器 draw_square", 4, _chk_1114_chal, "印出 side_length 行星號方陣", ("draw_square",)),
        ("11-1-5", "範例題", "多參數對應 print_student_record", 4, _chk_1115_demo, "請執行 11-1-5 範例格", ("print_student_record",)),
        ("11-1-5", "填空題", "多邊形周長 print_polygon_perimeter", 4, _chk_1115_fill, "依序傳入「正六邊形」、6、15", ("print_polygon_perimeter",)),
        ("11-1-5", "練習題", "座標位移播報 announce_move", 4, _chk_1115_prac, "接收 5 參數並計算新座標", ("announce_move",)),
        ("11-1-5", "挑戰題", "長方體體積報表 print_cuboid_volume", 4, _chk_1115_chal, "計算長*寬*高並印出體積", ("print_cuboid_volume",)),
        ("11-1-6", "範例題", "動作型函數與 None demo_greet_action", 4, _chk_1116_demo, "請執行 11-1-6 範例格", ("demo_o111",)),
        ("11-1-6", "填空題", "驗證 stts111 is None", 4, _chk_1116_fill, "填入 None 完成判定", ("stts111",)),
        ("11-1-6", "練習題", "事件日誌 log_event 與 log_res", 4, _chk_1116_prac, "定義無 return 的 log_event", ("log_res",)),
        ("11-1-6", "挑戰題", "雙動作回傳 results == [None, None]", 4, _chk_1116_chal, "收集 action_a/action_b 回傳值", ("results",)),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通函數定義、呼叫流程與參數傳入，考場零 WA！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，函數基礎觀念清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 11-1：函數定義（def）、呼叫流程與參數傳入基礎 —— 自動評分報告")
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
        "unit": "11-1",
        "unit_title": "函數定義（def）、呼叫流程與參數傳入基礎",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_11_1.py",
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
auto_grade_unit_11_1()

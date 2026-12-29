# ==============================================================================
# 🧪 《PythAPCS123》單元 11-3：參數傳遞機制與副作用防禦 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_11_3.py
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
NOTEBOOK_FILE = "PythAPCS123_11-3_parameter_passing_and_side_effects.ipynb"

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



def auto_grade_unit_11_3(env=None):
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

    def _is_static_false(node):
        return isinstance(node, ast.Constant) and not bool(node.value)

    def _is_static_true(node):
        return isinstance(node, ast.Constant) and bool(node.value)

    def _prune_dead_stmts(stmts):
        out = []
        for s in stmts:
            if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(s, ast.If):
                if _is_static_false(s.test):
                    out.extend(_prune_dead_stmts(s.orelse))
                    continue
                if _is_static_true(s.test):
                    out.extend(_prune_dead_stmts(s.body))
                    continue
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                ns.orelse = _prune_dead_stmts(s.orelse)
                out.append(ns)
                continue
            if isinstance(s, ast.While):
                if _is_static_false(s.test):
                    out.extend(_prune_dead_stmts(s.orelse))
                    continue
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                ns.orelse = _prune_dead_stmts(s.orelse)
                out.append(ns)
                continue
            if isinstance(s, (ast.For, ast.AsyncFor)):
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                ns.orelse = _prune_dead_stmts(s.orelse)
                out.append(ns)
                continue
            if isinstance(s, (ast.With, ast.AsyncWith)):
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                out.append(ns)
                continue
            if isinstance(s, ast.Try):
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                ns.orelse = _prune_dead_stmts(s.orelse)
                ns.finalbody = _prune_dead_stmts(s.finalbody)
                ns.handlers = []
                for h in s.handlers:
                    nh = copy.copy(h)
                    nh.body = _prune_dead_stmts(h.body)
                    ns.handlers.append(nh)
                out.append(ns)
                continue
            out.append(s)
        return out

    def _prune_dead_tree(tree):
        return ast.Module(body=_prune_dead_stmts(tree.body), type_ignores=[])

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
        "# [3] Code 填空題 11.3.1",
        "# [4] Code 練習題 11.3.1",
        "# [5] Code 挑戰題 11.3.1",
        "# [3] Code 填空題 11.3.2",
        "# [4] Code 練習題 11.3.2",
        "# [5] Code 挑戰題 11.3.2",
        "# [3] Code 填空題 11.3.3",
        "# [4] Code 練習題 11.3.3",
        "# [5] Code 挑戰題 11.3.3",
        "# [3] Code 填空題 11.3.4",
        "# [4] Code 練習題 11.3.4",
        "# [5] Code 挑戰題 11.3.4",
        "# [3] Code 填空題 11.3.5",
        "# [4] Code 練習題 11.3.5",
        "# [5] Code 挑戰題 11.3.5",
        "# [3] Code 填空題 11.3.6",
        "# [4] Code 練習題 11.3.6",
        "# [5] Code 挑戰題 11.3.6",
    )

    def _chk_1131_demo():
        c = _find_demo_cell(lambda x: "demo_try_to_modify" in x["top_names"])
        if c is None:
            return False, "請執行 11-3-1 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_onum") == 100 and ns.get("demo_otxt") == "原始報告":
            return True, "11-3-1 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1131_fill():
        c = _find_work_cell("# [3] Code 填空題 11.3.1", lambda x: "give_raise" in x["top_names"] and "crrn_slry" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-3-1 填空題作答（give_raise）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("give_raise")) or ns.get("crrn_slry") != 45000:
            return False, f"請補齊 return new_salary 與主程式接收（{err or ns.get('crrn_slry')}）"
        for args, exp in (((40000, 5000), 45000), ((30000, 2500), 32500), ((0, 100), 100)):
            ok2, ret, _o, _e = _call_fn(ns["give_raise"], *args)
            if not ok2 or ret != exp:
                return False, f"give_raise{args} 應回傳 {exp}"
        return True, "11-3-1 填空通過！"

    def _chk_1131_prac():
        c = _find_work_cell("# [4] Code 練習題 11.3.1", lambda x: "apply_discount" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-3-1 練習題作答（apply_discount）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("apply_discount")):
            return False, f"請定義 apply_discount(price, rate)（{err or '找不到函數'}）"
        for args, exp in (((1000, 0.8), 800), ((250, 0.75), 187), ((99, 0.5), 49)):
            ok2, ret, _o, _e = _call_fn(ns["apply_discount"], *args)
            if not ok2 or type(ret) is not int or ret != exp:
                return False, f"apply_discount{args} 應回傳整數 {exp}"
        return True, "11-3-1 練習通過！"

    def _chk_1131_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.3.1", lambda x: "caesar_shift" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-3-1 挑戰題作答（caesar_shift）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("caesar_shift")):
            return False, f"請定義 caesar_shift(text, shift)（{err or '找不到函數'}）"
        for args, exp in ((("ABC", 3), "DEF"), (("XYZ", 3), "ABC"), (("Z", 1), "A"), (("APCS", 0), "APCS"), (("HELLO", 26), "HELLO")):
            ok2, ret, _o, _e = _call_fn(ns["caesar_shift"], *args)
            if not ok2 or ret != exp:
                return False, f"caesar_shift{args} 應回傳 {exp!r}"
        return True, "11-3-1 挑戰通過！"

    def _chk_1132_demo():
        c = _find_demo_cell(lambda x: "demo_add_extra_bonus" in x["top_names"])
        if c is None:
            return False, "請執行 11-3-2 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_my_sc") == [85, 90, 95, 100] and isinstance(ns.get("demo_user"), dict) and ns["demo_user"].get("level") == "Elite":
            return True, "11-3-2 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1132_fill():
        c = _find_work_cell("# [3] Code 填空題 11.3.2", lambda x: "check_in" in x["top_names"] and "signed_list" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-3-2 填空題作答（check_in）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("check_in")) or not isinstance(ns.get("signed_list"), list):
            return False, f"請完成 check_in 並使用 append（{err or '找不到函數'}）"
        if 103 not in ns["signed_list"]:
            return False, "主程式簽到後 signed_list 應包含 103"
        lst = [1, 2]
        oid = id(lst)
        ok2, _r, _o, _e = _call_fn(ns["check_in"], lst, 9)
        if ok2 and lst == [1, 2, 9] and id(lst) == oid:
            return True, "11-3-2 填空通過！"
        return False, "check_in 應原地 append 元素且維持同一個串列物件"

    def _chk_1132_prac():
        c = _find_work_cell("# [4] Code 練習題 11.3.2", lambda x: "update_inventory" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-3-2 練習題作答（update_inventory）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("update_inventory")):
            return False, f"請定義 update_inventory(stock_dict, item, amount)（{err or '找不到函數'}）"
        d = {"apple": 10, "banana": 5}
        oid = id(d)
        ok1, _r1, _o1, _e1 = _call_fn(ns["update_inventory"], d, "apple", 5)
        ok2, _r2, _o2, _e2 = _call_fn(ns["update_inventory"], d, "orange", 8)
        if ok1 and ok2 and d == {"apple": 15, "banana": 5, "orange": 8} and id(d) == oid:
            return True, "11-3-2 練習通過！"
        return False, "update_inventory 應就地更新字典（累加既有品項、新增新項目）"

    def _chk_1132_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.3.2", lambda x: "apply_damage" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-3-2 挑戰題作答（apply_damage）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("apply_damage")):
            return False, f"請定義 apply_damage(team_hp_list, damage)（{err or '找不到函數'}）"
        hp = [100, 30, 10]
        oid = id(hp)
        ok1, _r1, _o1, _e1 = _call_fn(ns["apply_damage"], hp, 25)
        if not (ok1 and hp == [75, 5, 0] and id(hp) == oid):
            return False, "apply_damage 應就地扣減血量且最低為 0（不可回傳新串列替代原地修改）"
        ok2, _r2, _o2, _e2 = _call_fn(ns["apply_damage"], hp, 100)
        if ok2 and hp == [0, 0, 0] and id(hp) == oid:
            return True, "11-3-2 挑戰通過！"
        return False, "apply_damage 扣減超過血量時應歸零"

    def _chk_1133_demo():
        c = _find_demo_cell(lambda x: "demo_reset_by_reassign" in x["top_names"] and "demo_reset_by_clear" in x["top_names"])
        if c is None:
            return False, "請執行 11-3-3 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_dt") == [10, 20, 30] and ns.get("demo_dt_B") == []:
            return True, "11-3-3 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1133_fill():
        c = _find_work_cell("# [3] Code 填空題 11.3.3", lambda x: "reset_scores" in x["top_names"] and "my_scores" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-3-3 填空題作答（reset_scores）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("reset_scores")) or ns.get("my_scores") != []:
            return False, f"請原地清空 scores（如 scores.clear() 或 scores[:] = []）（{err or ns.get('my_scores')}）"
        a = [1, 2, 3]
        oid = id(a)
        ok2, _r, _o, _e = _call_fn(ns["reset_scores"], a)
        if ok2 and a == [] and id(a) == oid:
            return True, "11-3-3 填空通過！"
        return False, "reset_scores 必須原地清空且保留同一個串列物件"

    def _chk_1133_prac():
        c = _find_work_cell("# [4] Code 練習題 11.3.3", lambda x: "double_by_reassign" in x["top_names"] and "double_in_place" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-3-3 練習題作答（double_by_reassign / double_in_place）"
        fnode = _func_def_node(c["tree"], "double_by_reassign")
        if fnode is None or not fnode.args.args:
            return False, "double_by_reassign 必須接收串列參數"
        p0 = fnode.args.args[0].arg
        live_body = ast.Module(body=_prune_dead_stmts(fnode.body), type_ignores=[])
        has_reassign = any(
            isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == p0 for t in n.targets)
            and not (isinstance(n.value, ast.Name) and n.value.id == p0)
            for n in ast.walk(live_body)
        )
        if not has_reassign:
            return False, f"double_by_reassign 內部必須對參數 {p0} 重新賦值新串列（不可留空 pass）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("double_by_reassign")) or not callable(ns.get("double_in_place")):
            return False, f"請定義 double_by_reassign 與 double_in_place（{err or '找不到函數'}）"
        a = [1, 2, 3]
        ok1, _r1, _o1, _e1 = _call_fn(ns["double_by_reassign"], a)
        b = [1, 2, 3]
        oid = id(b)
        ok2, _r2, _o2, _e2 = _call_fn(ns["double_in_place"], b)
        c2 = [0, -5, 10]
        ok3, _r3, _o3, _e3 = _call_fn(ns["double_in_place"], c2)
        if ok1 and a == [1, 2, 3] and ok2 and b == [2, 4, 6] and id(b) == oid and ok3 and c2 == [0, -10, 20]:
            return True, "11-3-3 練習通過！"
        return False, "double_by_reassign 應不改原串列，double_in_place 應原地翻倍"

    def _chk_1133_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.3.3", lambda x: "filter_positive_in_place" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-3-3 挑戰題作答（filter_positive_in_place）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("filter_positive_in_place")):
            return False, f"請定義 filter_positive_in_place(nums)（{err or '找不到函數'}）"
        a = [-3, 0, 5, -1, 8, 2]
        oa = id(a)
        ok1, _r1, _o1, _e1 = _call_fn(ns["filter_positive_in_place"], a)
        b = [-1, -2, 0]
        ob = id(b)
        ok2, _r2, _o2, _e2 = _call_fn(ns["filter_positive_in_place"], b)
        if ok1 and ok2 and a == [5, 8, 2] and id(a) == oa and b == [] and id(b) == ob:
            return True, "11-3-3 挑戰通過！"
        return False, "filter_positive_in_place 應使用 nums[:] 原地只保留正數且 id 不變"

    def _chk_1134_demo():
        c = _find_demo_cell(lambda x: "demo_get_top_three_safely" in x["top_names"])
        if c is None:
            return False, "請執行 11-3-4 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_tthr") == [100, 95, 88] and ns.get("demo_exmsc") == [72, 95, 88, 60, 100, 84]:
            return True, "11-3-4 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1134_fill():
        c = _find_work_cell("# [3] Code 填空題 11.3.4", lambda x: "trimmed_sum" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-3-4 填空題作答（trimmed_sum）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("trimmed_sum")):
            return False, f"請在 trimmed_sum 使用 .copy()（{err or '找不到函數'}）"
        for src_lst, exp in (([10, 85, 90, 78, 100], 253), ([1, 5, 2, 9], 7)):
            snap = list(src_lst)
            ok2, ret, _o, _e = _call_fn(ns["trimmed_sum"], src_lst)
            if not ok2 or ret != exp or src_lst != snap:
                return False, "trimmed_sum 應回傳截尾總和且絕不可修改原串列"
        return True, "11-3-4 填空通過！"

    def _chk_1134_prac():
        c = _find_work_cell("# [4] Code 練習題 11.3.4", lambda x: "remove_negatives_safe" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-3-4 練習題作答（remove_negatives_safe）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("remove_negatives_safe")):
            return False, f"請定義 remove_negatives_safe(nums)（{err or '找不到函數'}）"
        for src_lst, exp in (([5, -2, 10, -8, 7], [5, 10, 7]), ([-1, -2, -3], []), ([0, 3, -1], [0, 3])):
            snap = list(src_lst)
            ok2, ret, _o, _e = _call_fn(ns["remove_negatives_safe"], src_lst)
            if not ok2 or ret != exp or src_lst != snap or ret is src_lst:
                return False, "remove_negatives_safe 應回傳過濾後新串列且原串列保持不變"
        return True, "11-3-4 練習通過！"

    def _chk_1134_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.3.4", lambda x: "apply_store_discount" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-3-4 挑戰題作答（apply_store_discount）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("apply_store_discount")):
            return False, f"請定義 apply_store_discount(catalog, discount_rate)（{err or '找不到函數'}）"
        for cat, rate, exp in (
            ({"書包": 800, "鋼筆": 200}, 0.8, {"書包": 640, "鋼筆": 160}),
            ({"A": 101}, 0.5, {"A": 50}),
        ):
            snap = dict(cat)
            ok2, ret, _o, _e = _call_fn(ns["apply_store_discount"], cat, rate)
            if not ok2 or not isinstance(ret, dict) or ret != exp or any(type(v) is not int for v in ret.values()) or cat != snap or ret is cat:
                return False, "apply_store_discount 應回傳打折取整的新字典且原字典完好不變"
        return True, "11-3-4 挑戰通過！"

    def _chk_1135_demo():
        c = _find_demo_cell(lambda x: "demo_calculate_fare" in x["top_names"])
        if c is None:
            return False, "請執行 11-3-5 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_fare1") == 185 and ns.get("demo_fare2") == 205 and ns.get("demo_fare3") == 250:
            return True, "11-3-5 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1135_fill():
        c = _find_work_cell("# [3] Code 填空題 11.3.5", lambda x: "banner" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-3-5 填空題作答（banner）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("banner")):
            return False, f"請將 padding 預設值設為 1（{err or '找不到函數'}）"
        ok1, r1, _o1, _e1 = _call_fn(ns["banner"], "Hi")
        ok2, r2, _o2, _e2 = _call_fn(ns["banner"], "Hi", border="#")
        ok3, r3, _o3, _e3 = _call_fn(ns["banner"], "A", "*", 2)
        if ok1 and ok2 and ok3 and r1 == "******\n* Hi *\n******" and r2 == "######\n# Hi #\n######" and r3 == "*******\n*  A  *\n*******":
            return True, "11-3-5 填空通過！"
        return False, "banner 預設參數 padding=1 或邊框輸出不符預期"

    def _chk_1135_prac():
        c = _find_work_cell("# [4] Code 練習題 11.3.5", lambda x: "power" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-3-5 練習題作答（power）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("power")):
            return False, f"請定義 power(base, exp=2)（{err or '找不到函數'}）"
        for args, exp in (((7,), 49), ((5,), 25), ((2, 5), 32), ((3, 0), 1)):
            ok2, ret, _o, _e = _call_fn(ns["power"], *args)
            if not ok2 or ret != exp:
                return False, f"power{args} 應回傳 {exp}"
        return True, "11-3-5 練習通過！"

    def _chk_1135_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.3.5", lambda x: "checkout" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-3-5 挑戰題作答（checkout）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("checkout")):
            return False, f"請定義 checkout(amount, discount=0.9, is_vip=False)（{err or '找不到函數'}）"
        checks = [
            ((1000,), {}, 900),
            ((1000, 0.8), {}, 800),
            ((1000,), {"is_vip": True}, 800),
            ((1000, 0.8, True), {}, 700),
            ((50,), {"is_vip": True}, 0),
        ]
        for args, kw, exp in checks:
            ok2, ret, _o, _e = _call_fn(ns["checkout"], *args, **kw)
            if not ok2 or type(ret) is not int or ret != exp:
                return False, f"checkout({args}, {kw}) 應回傳整數 {exp}"
        return True, "11-3-5 挑戰通過！"

    def _chk_1136_demo():
        c = _find_demo_cell(lambda x: "bad_add_student" in x["top_names"] and "good_add_student" in x["top_names"])
        if c is None:
            return False, "請執行 11-3-6 範例格"
        ok, _ns, out, err = _run_cell_sandbox(c["tree"])
        if ok and "['小明', '小華']" in out and "['小華']" in out:
            return True, "11-3-6 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1136_fill():
        c = _find_work_cell("# [3] Code 填空題 11.3.6", lambda x: "create_todo" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-3-6 填空題作答（create_todo）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("create_todo")):
            return False, f"請使用 todo_list=None 與 is None（{err or '找不到函數'}）"
        ok1, r1, _o1, _e1 = _call_fn(ns["create_todo"], "A")
        ok2, r2, _o2, _e2 = _call_fn(ns["create_todo"], "B")
        box = ["X"]
        ok3, r3, _o3, _e3 = _call_fn(ns["create_todo"], "Y", box)
        if ok1 and ok2 and ok3 and r1 == ["A"] and r2 == ["B"] and r1 is not r2 and r3 == ["X", "Y"] and r3 is box:
            return True, "11-3-6 填空通過！"
        return False, "create_todo 必須使用 None 預設參數避免跨呼叫污染"

    def _chk_1136_prac():
        c = _find_work_cell("# [4] Code 練習題 11.3.6", lambda x: "register_score" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-3-6 練習題作答（register_score）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("register_score")):
            return False, f"請定義 register_score(name, score, score_dict=None)（{err or '找不到函數'}）"
        ok1, d1, _o1, _e1 = _call_fn(ns["register_score"], "Alice", 95)
        ok2, d2, _o2, _e2 = _call_fn(ns["register_score"], "Bob", 88)
        ext = {"C": 70}
        ok3, d3, _o3, _e3 = _call_fn(ns["register_score"], "D", 80, ext)
        if ok1 and ok2 and ok3 and d1 == {"Alice": 95} and d2 == {"Bob": 88} and d1 is not d2 and d3 == {"C": 70, "D": 80} and d3 is ext:
            return True, "11-3-6 練習通過！"
        return False, "register_score 必須使用 score_dict=None 避免跨呼叫污染"

    def _chk_1136_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.3.6", lambda x: "collect_words" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-3-6 挑戰題作答（collect_words）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("collect_words")):
            return False, f"請定義 collect_words(word, container=None)（{err or '找不到函數'}）"
        ok1, c1, _o1, _e1 = _call_fn(ns["collect_words"], "a")
        ok2, c2, _o2, _e2 = _call_fn(ns["collect_words"], "b")
        box = ["init"]
        ok3, c3, _o3, _e3 = _call_fn(ns["collect_words"], "new", box)
        if ok1 and ok2 and ok3 and c1 == ["a"] and c2 == ["b"] and c1 is not c2 and c3 == ["init", "new"] and c3 is box:
            return True, "11-3-6 挑戰通過！"
        return False, "collect_words 應在預設時建立獨立串列、傳入容器時就地追加"

    test_cases = [
        ("11-3-1", "範例題", "不可變物件傳遞 demo_try_to_modify", 5, _chk_1131_demo, "請執行 11-3-1 範例格", ("demo_onum",)),
        ("11-3-1", "填空題", "調薪函數 give_raise 與 return", 5, _chk_1131_fill, "填入 new_salary 與參數", ("crrn_slry",)),
        ("11-3-1", "練習題", "商品折扣計算 apply_discount", 5, _chk_1131_prac, "回傳 int(price * rate)", ("apply_discount",)),
        ("11-3-1", "挑戰題", "凱薩位移加密 caesar_shift", 5, _chk_1131_chal, "以 ord/chr 位移並循環", ("caesar_shift",)),
        ("11-3-2", "範例題", "可變物件連動修改 demo_add_extra_bonus", 4, _chk_1132_demo, "請執行 11-3-2 範例格", ("demo_my_sc",)),
        ("11-3-2", "填空題", "簽到簿原地追加 check_in", 4, _chk_1132_fill, "填入 append 與 103", ("signed_list",)),
        ("11-3-2", "練習題", "字典庫存更新 update_inventory", 4, _chk_1132_prac, "就地累加或新增品項庫存", ("update_inventory",)),
        ("11-3-2", "挑戰題", "血量原地扣減 apply_damage", 4, _chk_1132_chal, "就地扣減且最低為 0", ("apply_damage",)),
        ("11-3-3", "範例題", "重新賦值 vs 原地清空範例", 4, _chk_1133_demo, "請執行 11-3-3 範例格", ("demo_dt_B",)),
        ("11-3-3", "填空題", "原地清空 reset_scores", 4, _chk_1133_fill, "填入 clear 或切片賦值", ("my_scores",)),
        ("11-3-3", "練習題", "reassign vs in_place 翻倍", 4, _chk_1133_prac, "實作兩種翻倍對照", ("double_in_place",)),
        ("11-3-3", "挑戰題", "切片賦值 filter_positive_in_place", 4, _chk_1133_chal, "使用 nums[:] 就地過濾正數", ("filter_positive_in_place",)),
        ("11-3-4", "範例題", "防禦性複製 demo_get_top_three_safely", 4, _chk_1134_demo, "請執行 11-3-4 範例格", ("demo_tthr",)),
        ("11-3-4", "填空題", "截尾總和 trimmed_sum 與 copy()", 4, _chk_1134_fill, "填入 copy 保護原串列", ("trimmed_sum",)),
        ("11-3-4", "練習題", "安全過濾負數 remove_negatives_safe", 4, _chk_1134_prac, "回傳新串列且原串列不變", ("remove_negatives_safe",)),
        ("11-3-4", "挑戰題", "字典防禦性特價 apply_store_discount", 4, _chk_1134_chal, "複製字典打折取整回傳", ("apply_store_discount",)),
        ("11-3-5", "範例題", "預設參數 demo_calculate_fare", 4, _chk_1135_demo, "請執行 11-3-5 範例格", ("demo_fare1",)),
        ("11-3-5", "填空題", "邊框文字預設參數 banner", 4, _chk_1135_fill, "padding 預設值填入 1", ("banner",)),
        ("11-3-5", "練習題", "次方預設參數 power(base, exp=2)", 4, _chk_1135_prac, "exp 預設為 2", ("power",)),
        ("11-3-5", "挑戰題", "多重預設參數 checkout", 4, _chk_1135_chal, "支援 discount=0.9, is_vip=False", ("checkout",)),
        ("11-3-6", "範例題", "可變預設參數災難 vs None", 4, _chk_1136_demo, "請執行 11-3-6 範例格", ("good_add_student",)),
        ("11-3-6", "填空題", "安全待辦清單 create_todo", 4, _chk_1136_fill, "填入 None 完成獨立清單", ("create_todo",)),
        ("11-3-6", "練習題", "安全成績登記簿 register_score", 4, _chk_1136_prac, "score_dict=None 動態建字典", ("register_score",)),
        ("11-3-6", "挑戰題", "獨立文字收集器 collect_words", 4, _chk_1136_chal, "container=None 避免交叉污染", ("collect_words",)),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通參數傳遞、防禦性複製與安全預設值，考場零 WA！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，參數副作用防禦觀念清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 11-3：參數傳遞機制與副作用防禦 —— 自動評分報告")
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
        "unit": "11-3",
        "unit_title": "參數傳遞機制與副作用防禦",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_11_3.py",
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
auto_grade_unit_11_3()

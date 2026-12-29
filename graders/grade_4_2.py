# ==============================================================================
# 🧪 《PythAPCS123》單元 4-2：print() 分隔符號參數 sep —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_4_2.py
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
NOTEBOOK_FILE = "PythAPCS123_4-2_print_separator_sep.ipynb"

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


def auto_grade_unit_4_2(env=None):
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
        return cell["is_demo"] or "[2] Code 範例區" in _comment_lines(cell["src"])

    def _is_tagged_other(cell, own_tag):
        cm = _comment_lines(cell["src"])
        return any(t != own_tag and t in cm for t in ALL_TAGS)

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

    def _find_demo_cell(pred):
        return _latest_cell(
            cells,
            lambda cell: _is_demo_cell(cell) and pred(cell),
            include_demo=True,
        )

    def _is_int(v):
        return type(v) is int

    def _is_num(v):
        return type(v) in (int, float)

    def _is_str(v):
        return type(v) is str

    def _value_expr(v):
        return ast.parse(repr(v), mode="eval").body

    def _rewrite_overrides(tree, overrides):
        t = copy.deepcopy(tree)
        replaced = set()
        new_body = []
        for stmt in t.body:
            # 覆寫測資時略過頂層 assert，避免原格內建 assert 誤殺正常作答
            if isinstance(stmt, ast.Assert):
                continue
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                tgt = stmt.targets[0]
                if isinstance(tgt, ast.Name) and tgt.id in overrides and tgt.id not in replaced:
                    nm = tgt.id
                    replaced.add(nm)
                    ns = ast.Assign(
                        targets=[ast.Name(id=nm, ctx=ast.Store())],
                        value=_value_expr(overrides[nm]),
                    )
                    ast.copy_location(ns, stmt)
                    new_body.append(ns)
                    continue
                if isinstance(tgt, (ast.Tuple, ast.List)) and isinstance(stmt.value, (ast.Tuple, ast.List)) and len(tgt.elts) == len(stmt.value.elts):
                    new_elts = list(stmt.value.elts)
                    changed = False
                    for idx, elt in enumerate(tgt.elts):
                        if isinstance(elt, ast.Name) and elt.id in overrides and elt.id not in replaced:
                            replaced.add(elt.id)
                            new_elts[idx] = _value_expr(overrides[elt.id])
                            changed = True
                    if changed:
                        new_val = ast.Tuple(elts=new_elts, ctx=ast.Load()) if isinstance(stmt.value, ast.Tuple) else ast.List(elts=new_elts, ctx=ast.Load())
                        ns = ast.Assign(targets=[tgt], value=new_val)
                        ast.copy_location(ns, stmt)
                        new_body.append(ns)
                        continue
            if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.target.id in overrides and stmt.target.id not in replaced:
                nm = stmt.target.id
                replaced.add(nm)
                ns = ast.Assign(
                    targets=[ast.Name(id=nm, ctx=ast.Store())],
                    value=_value_expr(overrides[nm]),
                )
                ast.copy_location(ns, stmt)
                new_body.append(ns)
                continue
            new_body.append(stmt)
        # 若某覆寫鍵未曾在頂層直接賦值，於頂部補插賦值語句
        missing_keys = [k for k in overrides if k not in replaced]
        prefix = []
        for nm in missing_keys:
            ns = ast.Assign(
                targets=[ast.Name(id=nm, ctx=ast.Store())],
                value=_value_expr(overrides[nm]),
            )
            prefix.append(ns)
        t.body = prefix + new_body
        ast.fix_missing_locations(t)
        return t

    def _run_cell(tree, overrides=None, step_limit=50000):
        t = _rewrite_overrides(tree, overrides) if overrides else copy.deepcopy(tree)
        buf = io.StringIO()
        calls = []
        real_print = print

        def _fake_input(prompt=""):
            raise EOFError("EOF when reading a line")

        def _spy_print(*args, **kwargs):
            calls.append((args, dict(kwargs)))
            if "file" not in kwargs or kwargs["file"] is None:
                kw = dict(kwargs)
                kw["file"] = buf
                real_print(*args, **kw)
            else:
                real_print(*args, **kwargs)

        steps = [0]

        def _tracer(frame, event, arg):
            if event == "line":
                steps[0] += 1
                if steps[0] > step_limit:
                    raise RuntimeError("Loop limit exceeded")
            return _tracer

        old_stdout = sys.stdout
        old_stdin = sys.stdin
        old_trace = sys.gettrace()
        ns = {"__name__": "__main__", "input": _fake_input, "print": _spy_print}
        try:
            sys.stdout = buf
            sys.stdin = io.StringIO("")
            sys.settrace(_tracer)
            exec(compile(t, "<student>", "exec"), ns, ns)
            return True, buf.getvalue(), ns, calls
        except Exception:
            return False, buf.getvalue(), ns, calls
        finally:
            sys.settrace(old_trace)
            sys.stdout = old_stdout
            sys.stdin = old_stdin

    def _is_static_false(node):
        if isinstance(node, ast.Constant):
            return node.value in (False, 0, 0.0, "", None)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not) and isinstance(node.operand, ast.Constant):
            return bool(node.operand.value) is True
        return False

    def _is_static_true(node):
        if isinstance(node, ast.Constant):
            return node.value not in (False, 0, 0.0, "", None)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not) and isinstance(node.operand, ast.Constant):
            return bool(node.operand.value) is False
        return False

    def _collect_live_print_args(stmts):
        nodes = []
        for st in stmts:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(st, ast.If):
                if _is_static_false(st.test):
                    nodes.extend(_collect_live_print_args(st.orelse))
                elif _is_static_true(st.test):
                    nodes.extend(_collect_live_print_args(st.body))
                else:
                    nodes.extend(_collect_live_print_args(st.body))
                    nodes.extend(_collect_live_print_args(st.orelse))
                continue
            if isinstance(st, ast.While):
                if _is_static_false(st.test):
                    nodes.extend(_collect_live_print_args(st.orelse))
                else:
                    nodes.extend(_collect_live_print_args(st.body))
                    nodes.extend(_collect_live_print_args(st.orelse))
                continue
            if isinstance(st, (ast.For, ast.AsyncFor)):
                nodes.extend(_collect_live_print_args(st.body))
                nodes.extend(_collect_live_print_args(st.orelse))
                continue
            if isinstance(st, (ast.With, ast.AsyncWith)):
                nodes.extend(_collect_live_print_args(st.body))
                continue
            if isinstance(st, ast.Try):
                nodes.extend(_collect_live_print_args(st.body))
                for h in st.handlers:
                    nodes.extend(_collect_live_print_args(h.body))
                nodes.extend(_collect_live_print_args(st.orelse))
                nodes.extend(_collect_live_print_args(st.finalbody))
                continue
            for n in ast.walk(st):
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "print":
                    nodes.extend(n.args)
        return nodes

    def _has_op_in_print_args(tree, op_types):
        for arg in _collect_live_print_args(tree.body):
            for sub in ast.walk(arg):
                if isinstance(sub, op_types):
                    return True
        return False

    def _has_call_in_print_args(tree, name):
        for arg in _collect_live_print_args(tree.body):
            for sub in ast.walk(arg):
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) and sub.func.id == name:
                    return True
        return False

    def _has_int_token(text, num):
        return bool(re.search(rf"(?<![\d.]){re.escape(str(num))}(?![\d.])", text))

    def _extract_numbers(text):
        return [float(m.group(0)) for m in re.finditer(r"-?\d+(?:\.\d+)?", text)]

    def _exact_demo_match(expected_out, name_hint=None, comment_hint=None):
        def _pred(c):
            if name_hint and not all(k in c["top_names"] for k in name_hint):
                return False
            if comment_hint and comment_hint not in _comment_lines(c["src"]):
                return False
            ok, out, _ns, _calls = _run_cell(c["tree"])
            return ok and out == expected_out
        cell = _find_demo_cell(_pred)
        if cell is not None:
            return True
        # 備援：學生自行貼上無註解範例格重跑（不可與任何作答題 tag 重疊）
        for c in reversed(cells):
            if any(t in _comment_lines(c["src"]) for t in ALL_TAGS):
                continue
            if name_hint and not all(k in c["top_names"] for k in name_hint):
                continue
            ok, out, _ns, _calls = _run_cell(c["tree"])
            if ok and out == expected_out:
                return True
        return False

    ALL_TAGS = (
        "朝會播報三位模範生", "運動會大隊接力", "第一次段考結束",
        "社團活動日期公告", "短跑選手衝線", "零件生產線",
        "超商收銀機", "包裹分揀系統", "密碼箱數字解鎖",
        "羽球雙打", "高雄歷史文化旅行路線", "三階段進度條",
        "機器人啟動", "數學小老師", "數值分析三部曲",
    )

    def _chk_421_demo(_g):
        exp = "小明 小華 小強\n小明 小華 小強\n90 85 95\n單獨一人\n"
        if _exact_demo_match(exp, name_hint=("demo_sc_a", "demo_sc_b", "demo_sc_c")):
            return True, "已執行 4-2-1 範例：觀察 sep 預設空格效果！"
        return False, "請先點擊 4-2-1 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_421_fill(_g):
        c = _find_work_cell("朝會播報三位模範生", lambda x: {"name1", "name2", "name3"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到 4-2-1 填空題儲存格，請填入 sep=' ' 並執行！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and len(calls0) == 1 and len(calls0[0][0]) == 3 and calls0[0][1].get("sep") == " "
                and ns0.get("name1") == "王小明" and out0 == "王小明 李小華 張小強\n"):
            return False, "請確認使用 sep=' ' 輸出 name1, name2, name3！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"name1": "陳一", "name2": "林二", "name3": "黃三"})
        if not (ok1 and len(calls1) == 1 and calls1[0][1].get("sep") == " " and out1 == "陳一 林二 黃三\n"):
            return False, "請直接印出變數 name1, name2, name3，勿寫死姓名！"
        return True, "sep 參數填寫正確：成功使用 sep=' ' 輸出學生姓名！"

    def _chk_421_prac(_g):
        c = _find_work_cell("運動會大隊接力", lambda x: {"num1", "num2", "num3"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 num1, num2, num3 的 4-2-1 練習題儲存格！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(k in ns0 for k in ("num1", "num2", "num3")) and len(calls0) == 1):
            return False, "原格執行失敗或缺少變數，請先確認可直接無錯執行！"
        for a, b, d in ((7, 12, 25), (101, 205, 310), (3, 9, 88)):
            ok, out, _ns, calls = _run_cell(c["tree"], {"num1": a, "num2": b, "num3": d})
            if not (ok and len(calls) == 1 and len(calls[0][0]) == 3 and "sep" in calls[0][1]
                    and calls[0][1]["sep"] == " " and out == f"{a} {b} {d}\n"):
                return False, "請明確加上 sep=' '，並以 print(num1, num2, num3, sep=' ') 輸出！"
        return True, "選手號碼牌輸出正確！"

    def _chk_421_chal(_g):
        c = _find_work_cell("第一次段考結束", lambda x: {"chinese", "english", "math", "total_score"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 chinese, english, math, total_score 的 4-2-1 挑戰題儲存格！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(_is_int(ns0.get(k)) for k in ("chinese", "english", "math", "total_score"))
                and ns0["chinese"] == 92 and ns0["english"] == 88 and ns0["math"] == 95 and ns0["total_score"] == 275
                and len(calls0) == 1 and len(calls0[0][0]) == 4 and "sep" in calls0[0][1]
                and calls0[0][1]["sep"] == " " and out0 == "92 88 95 275\n"):
            return False, "請建立純整數 chinese=92, english=88, math=95 與 total_score=275，並以 sep=' ' 輸出 4 個項目！"
        ok1, out1, ns1, calls1 = _run_cell(c["tree"], {"chinese": 70, "english": 81, "math": 64})
        if not (ok1 and ns1.get("total_score") == 215 and len(calls1) == 1 and calls1[0][1].get("sep") == " " and out1 == "70 81 64 215\n"):
            return False, "請以 chinese + english + math 動態計算 total_score，勿寫死 275！"
        return True, "成績單計算與輸出完成：總分=275 分！"

    def _chk_422_demo(_g):
        exp = "蘋果,香蕉,芒果\n0912-345-678\n2026/9/15\n14:30:45\n"
        if _exact_demo_match(exp, name_hint=("demo_p1042", "demo_year", "demo_hr")):
            return True, "已執行 4-2-2 範例：觀察常用標點分隔符號！"
        return False, "請先點擊 4-2-2 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_422_fill(_g):
        c = _find_work_cell("社團活動日期公告", lambda x: {"event_year", "evnt_mnth", "event_day"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到 4-2-2 填空題儲存格，請填入 sep='/' 並執行！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and len(calls0) == 1 and len(calls0[0][0]) == 3 and calls0[0][1].get("sep") == "/"
                and ns0.get("event_year") == 2026 and out0 == "2026/10/31\n"):
            return False, "請確認使用 sep='/' 輸出 event_year, evnt_mnth, event_day！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"event_year": 2027, "evnt_mnth": 3, "event_day": 5})
        if not (ok1 and len(calls1) == 1 and calls1[0][1].get("sep") == "/" and out1 == "2027/3/5\n"):
            return False, "請直接印出變數，勿寫死日期！"
        return True, "日期分隔符號設定正確：sep='/'！"

    def _chk_422_prac(_g):
        c = _find_work_cell("短跑選手衝線", lambda x: {"h", "m", "sec"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 h, m, sec 的 4-2-2 練習題儲存格！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(k in ns0 for k in ("h", "m", "sec")) and len(calls0) == 1):
            return False, "原格執行失敗或缺少變數，請先確認可直接無錯執行！"
        for hv, mv, sv in ((1, 15, 42), (0, 48, 19), (2, 5, 9)):
            ok, out, _ns, calls = _run_cell(c["tree"], {"h": hv, "m": mv, "sec": sv})
            if not (ok and len(calls) == 1 and len(calls[0][0]) == 3 and calls[0][1].get("sep") == ":"
                    and out == f"{hv}:{mv}:{sv}\n"):
                return False, "請使用 print(h, m, sec, sep=':') 輸出時間成績！"
        return True, "計時成績冒號分隔格式化完成！"

    def _chk_422_chal(_g):
        c = _find_work_cell("零件生產線", lambda x: {"factory_code", "machine_id", "batch_no"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 factory_code, machine_id, batch_no 的 4-2-2 挑戰題儲存格！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and ns0.get("factory_code") == "TW" and _is_int(ns0.get("machine_id")) and ns0["machine_id"] == 8
                and _is_int(ns0.get("batch_no")) and ns0["batch_no"] == 502
                and len(calls0) == 1 and len(calls0[0][0]) == 3 and calls0[0][1].get("sep") == "-"
                and out0 == "TW-8-502\n"):
            return False, "請建立 factory_code='TW', machine_id=8, batch_no=502，並用 sep='-' 輸出 TW-8-502！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"factory_code": "JP", "machine_id": 12, "batch_no": 99})
        if not (ok1 and len(calls1) == 1 and calls1[0][1].get("sep") == "-" and out1 == "JP-12-99\n"):
            return False, "請使用變數搭配 sep='-' 動態輸出零件標籤！"
        return True, "零件標籤產製成功：TW-8-502！"

    def _chk_423_demo(_g):
        exp = "考試成績： 100 分\n考試成績：100分\n$450\n85%\n389\n"
        if _exact_demo_match(exp, name_hint=("demo_sc042", "demo_p042", "demo_rt", "demo_d1")):
            return True, "已執行 4-2-3 範例：觀察 sep='' 無縫黏合效果！"
        return False, "請先點擊 4-2-3 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_423_fill(_g):
        c = _find_work_cell("超商收銀機", lambda x: "total" in x["top_names"])
        if c is None:
            return False, "找不到 4-2-3 填空題儲存格，請填入 sep='' 並執行！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and len(calls0) == 1 and len(calls0[0][0]) >= 2 and calls0[0][1].get("sep") == ""
                and _is_int(ns0.get("total")) and ns0["total"] == 250 and out0 == "NT$250\n"):
            return False, "請確認使用 sep='' 緊密輸出 NT$250！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"total": 980})
        if not (ok1 and len(calls1) == 1 and calls1[0][1].get("sep") == "" and out1 == "NT$980\n"):
            return False, "請印出變數 total，勿寫死 250！"
        return True, "無縫貼合設定正確：sep=''！"

    def _chk_423_prac(_g):
        c = _find_work_cell("包裹分揀系統", lambda x: {"zip_code", "ar042"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 zip_code 與 ar042 的 4-2-3 練習題儲存格！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(k in ns0 for k in ("zip_code", "ar042")) and len(calls0) == 1):
            return False, "原格執行失敗或缺少變數，請先確認可直接無錯執行！"
        for zc, ar in ((842, "高雄市旗山區"), (843, "高雄市美濃區"), (100, "台北市中正區")):
            ok, out, _ns, calls = _run_cell(c["tree"], {"zip_code": zc, "ar042": ar})
            if not (ok and len(calls) == 1 and len(calls[0][0]) == 2 and calls[0][1].get("sep") == ""
                    and out == f"{zc}{ar}\n"):
                return False, "請使用 print(zip_code, ar042, sep='') 緊密輸出郵遞區號與行政區！"
        return True, "郵遞地址緊密合併成功！"

    def _chk_423_chal(_g):
        c = _find_work_cell("密碼箱數字解鎖", lambda x: {"lock_a", "lock_b", "lock_c"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 lock_a, lock_b, lock_c 的 4-2-3 挑戰題儲存格！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(_is_int(ns0.get(k)) for k in ("lock_a", "lock_b", "lock_c"))
                and ns0["lock_a"] == 7 and ns0["lock_b"] == 3 and ns0["lock_c"] == 5
                and len(calls0) == 1 and len(calls0[0][0]) == 4 and calls0[0][1].get("sep") == ""
                and out0 == "KEY735\n"):
            return False, "請建立純整數 lock_a=7, lock_b=3, lock_c=5，並用單一 print('KEY', lock_a, lock_b, lock_c, sep='') 輸出！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"lock_a": 9, "lock_b": 0, "lock_c": 4})
        if not (ok1 and len(calls1) == 1 and calls1[0][1].get("sep") == "" and out1 == "KEY904\n"):
            return False, "請直接串聯變數 lock_a, lock_b, lock_c，勿寫死 KEY735！"
        return True, "寶箱通關金鑰產製成功：KEY735！"

    def _chk_424_demo(_g):
        exp = "森林入口 -> 精靈之泉 -> 龍之巢穴\n紅衫巨龍隊 vs 藍甲飛鷹隊\n艾爾登小勇士 | 42 | SS級\n金牌 ★ 銀牌 ★ 銅牌\n"
        if _exact_demo_match(exp, name_hint=("demo_st1", "demo_t_red", "demo_ply", "demo_star1")):
            return True, "已執行 4-2-4 範例：觀察多字元字串分隔效果！"
        return False, "請先點擊 4-2-4 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_424_fill(_g):
        c = _find_work_cell("羽球雙打", lambda x: {"team1", "team2"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到 4-2-4 填空題儲存格，請填入 ' vs ' 並執行！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and len(calls0) == 1 and len(calls0[0][0]) == 2 and calls0[0][1].get("sep") == " vs "
                and ns0.get("team1") == "旗美猛虎隊" and out0 == "旗美猛虎隊 vs 旗山雄鷹隊\n"):
            return False, "請填入包含前後空格的 sep=' vs ' 並輸出 team1, team2！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"team1": "甲隊", "team2": "乙隊"})
        if not (ok1 and len(calls1) == 1 and calls1[0][1].get("sep") == " vs " and out1 == "甲隊 vs 乙隊\n"):
            return False, "請直接印出變數 team1, team2，勿寫死隊名！"
        return True, "對決分隔字串設定正確：sep=' vs '！"

    def _chk_424_prac(_g):
        c = _find_work_cell("高雄歷史文化旅行路線", lambda x: {"s1042", "s2042", "s3042"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 s1042, s2042, s3042 的 4-2-4 練習題儲存格！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(k in ns0 for k in ("s1042", "s2042", "s3042")) and len(calls0) == 1):
            return False, "原格執行失敗或缺少變數，請先確認可直接無錯執行！"
        for a, b, d in (("旗山老街", "美濃客家文物館", "六龜溫泉"), ("駁二特區", "西子灣", "旗津燈塔"), ("A站", "B站", "C站")):
            ok, out, _ns, calls = _run_cell(c["tree"], {"s1042": a, "s2042": b, "s3042": d})
            if not (ok and len(calls) == 1 and len(calls[0][0]) == 3 and calls[0][1].get("sep") == " -> "
                    and out == f"{a} -> {b} -> {d}\n"):
                return False, "請使用 print(s1042, s2042, s3042, sep=' -> ') 串聯輸出！"
        return True, "旅遊景點箭頭路線圖輸出完成！"

    def _chk_424_chal(_g):
        c = _find_work_cell("三階段進度條", lambda x: {"phase1", "phase2", "phase3"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 phase1, phase2, phase3 的 4-2-4 挑戰題儲存格！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and ns0.get("phase1") == "需求分析" and ns0.get("phase2") == "程式實作" and ns0.get("phase3") == "測試發布"
                and len(calls0) == 1 and len(calls0[0][0]) == 3 and calls0[0][1].get("sep") == " ==> "
                and out0 == "需求分析 ==> 程式實作 ==> 測試發布\n"):
            return False, "請建立 phase1~phase3，並用單一 print() 搭配 sep=' ==> ' 輸出！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"phase1": "設計", "phase2": "開發", "phase3": "上線"})
        if not (ok1 and len(calls1) == 1 and calls1[0][1].get("sep") == " ==> " and out1 == "設計 ==> 開發 ==> 上線\n"):
            return False, "請直接印出變數 phase1~phase3，勿寫死文字！"
        return True, "專題進度條雙箭頭看板輸出成功！"

    def _chk_425_demo(_g):
        exp = "【旗美公告】\n1. 週三全校大掃除\n2. 週五社團成果發表\n100\n200\n300\n姓名\t國文\t數學\n小明\t95\t88\n小美\t100\t92\n"
        if _exact_demo_match(exp, name_hint=("demo_n042", "demo_nm21", "demo_num3")):
            return True, "已執行 4-2-5 範例：觀察 sep='\\n' 與 sep='\\t' 效果！"
        return False, "請先點擊 4-2-5 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_425_fill(_g):
        c = _find_work_cell("機器人啟動", lambda x: {"status1", "status2", "status3"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到 4-2-5 填空題儲存格，請填入 '\\n' 並執行！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and len(calls0) == 1 and len(calls0[0][0]) == 3 and calls0[0][1].get("sep") == "\n"
                and ns0.get("status1") == "核心電源正常" and out0 == "核心電源正常\n導航雷達就緒\n連線基地台成功\n"):
            return False, "請在 sep= 填入 '\\n' 讓三個狀態各自成行輸出！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"status1": "OK1", "status2": "OK2", "status3": "OK3"})
        if not (ok1 and len(calls1) == 1 and calls1[0][1].get("sep") == "\n" and out1 == "OK1\nOK2\nOK3\n"):
            return False, "請直接印出變數 status1, status2, status3！"
        return True, "換行分隔跳脫字元設定正確：sep='\\n'！"

    def _chk_425_prac(_g):
        c = _find_work_cell("數學小老師", lambda x: {"quotient", "remainder", "abs_val"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 quotient, remainder, abs_val 的 4-2-5 練習題儲存格！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(k in ns0 for k in ("quotient", "remainder", "abs_val")) and len(calls0) == 1):
            return False, "原格執行失敗或缺少變數，請先確認可直接無錯執行！"
        for q, r, av in ((5, 2, 17), (12, 0, 96), (9, 4, 31)):
            ok, out, _ns, calls = _run_cell(c["tree"], {"quotient": q, "remainder": r, "abs_val": av})
            if not (ok and len(calls) == 1 and len(calls[0][0]) == 3 and calls[0][1].get("sep") == "\n"
                    and out == f"{q}\n{r}\n{av}\n"):
                return False, "請使用單一 print(quotient, remainder, abs_val, sep='\\n') 垂直輸出！"
        return True, "運算結果分行垂直輸出正確！"

    def _chk_425_chal(_g):
        c = _find_work_cell("數值分析三部曲", lambda x: {"lhs29", "rhs8", "val_sum", "val_diff", "val_div"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 lhs29, rhs8, val_sum, val_diff, val_div 的 4-2-5 挑戰題儲存格！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(_is_int(ns0.get(k)) for k in ("lhs29", "rhs8", "val_sum", "val_diff", "val_div"))
                and ns0["lhs29"] == 29 and ns0["rhs8"] == 8
                and ns0["val_sum"] == 37 and ns0["val_diff"] == 21 and ns0["val_div"] == 3
                and len(calls0) == 1 and len(calls0[0][0]) == 3 and calls0[0][1].get("sep") == "\n"
                and out0 == "37\n21\n3\n"):
            return False, "請計算純整數 val_sum(37)、val_diff(21)、val_div(3)，並以單一 print() 搭配 sep='\\n' 輸出！"
        for lv, rv, exp_s, exp_d, exp_q in ((7, 25, 32, 18, 0), (50, 7, 57, 43, 7)):
            ok1, out1, ns1, calls1 = _run_cell(c["tree"], {"lhs29": lv, "rhs8": rv})
            if not (ok1 and ns1.get("val_sum") == exp_s and ns1.get("val_diff") == exp_d and ns1.get("val_div") == exp_q
                    and len(calls1) == 1 and calls1[0][1].get("sep") == "\n"
                    and out1 == f"{exp_s}\n{exp_d}\n{exp_q}\n"):
                return False, "請用 abs(lhs29 - rhs8) 等公式動態計算三項數值，勿寫死常數！"
        return True, "數值分析三部曲計算與單行輸出正確！"

    test_cases = [
        # 4-2-1 (20 分)
        ("4-2-1", "範例題", "執行範例：認識 sep 參數與預設空格", 5, ("demo_sc_a", "demo_sc_b", "demo_sc_c"), _chk_421_demo),
        ("4-2-1", "填空題", "認識 sep 參數與預設空格 (sep=' ')", 5, ("name1", "name2", "name3"), _chk_421_fill),
        ("4-2-1", "練習題", "接力選手號碼牌 (num1, num2, num3, sep=' ')", 5, ("num1", "num2", "num3"), _chk_421_prac),
        ("4-2-1", "挑戰題", "三科成績與總分計算輸出 (total_score)", 5, ("chinese", "english", "math", "total_score"), _chk_421_chal),
        # 4-2-2 (20 分)
        ("4-2-2", "範例題", "執行範例：自訂常用標點符號分隔", 5, ("demo_p1042", "demo_year", "demo_hr"), _chk_422_demo),
        ("4-2-2", "填空題", "活動日期斜線分隔 (sep='/')", 5, ("event_year", "evnt_mnth", "event_day"), _chk_422_fill),
        ("4-2-2", "練習題", "衝線成績冒號分隔 (h, m, sec, sep=':')", 5, ("h", "m", "sec"), _chk_422_prac),
        ("4-2-2", "挑戰題", "零件識別標籤連字號分隔", 5, ("factory_code", "machine_id", "batch_no"), _chk_422_chal),
        # 4-2-3 (20 分)
        ("4-2-3", "範例題", "執行範例：空字串 sep='' 無縫黏合", 5, ("demo_sc042", "demo_p042", "demo_rt", "demo_d1"), _chk_423_demo),
        ("4-2-3", "填空題", "超商結帳金額緊密貼合 (sep='')", 5, ("total",), _chk_423_fill),
        ("4-2-3", "練習題", "郵遞區號與行政區緊密輸出", 5, ("zip_code", "ar042"), _chk_423_prac),
        ("4-2-3", "挑戰題", "密碼箱通關金鑰無縫組合", 5, ("lock_a", "lock_b", "lock_c"), _chk_423_chal),
        # 4-2-4 (20 分)
        ("4-2-4", "範例題", "執行範例：多字元字串與箭頭分隔", 5, ("demo_st1", "demo_t_red", "demo_ply", "demo_star1"), _chk_424_demo),
        ("4-2-4", "填空題", "羽球對決看板文字分隔 (sep=' vs ')", 5, ("team1", "team2"), _chk_424_fill),
        ("4-2-4", "練習題", "高雄歷史文化路線箭頭串聯", 5, ("s1042", "s2042", "s3042"), _chk_424_prac),
        ("4-2-4", "挑戰題", "專題三階段進度條雙箭頭", 5, ("phase1", "phase2", "phase3"), _chk_424_chal),
        # 4-2-5 (20 分)
        ("4-2-5", "範例題", "執行範例：跳脫分隔字元換行與跳格", 5, ("demo_n042", "demo_nm21", "demo_num3"), _chk_425_demo),
        ("4-2-5", "填空題", "機器人狀態換行跳脫字元 (sep='\\n')", 5, ("status1", "status2", "status3"), _chk_425_fill),
        ("4-2-5", "練習題", "商數、餘數、絕對值垂直輸出", 5, ("quotient", "remainder", "abs_val"), _chk_425_prac),
        ("4-2-5", "挑戰題", "APCS 數值分析三部曲單行輸出", 5, ("lhs29", "rhs8", "val_sum", "val_diff", "val_div"), _chk_425_chal),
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
        badge = "🏆 滿分榮譽大師（王者金牌 🥇）—— 恭喜完美解鎖 print() 分隔符號 sep 所有技巧！"
    elif total_score >= 80:
        badge = "🥈 卓越進階工程師（銀牌徽章 🥈）—— 表現相當亮眼，只差一點點就滿分囉！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 4-2：print() 分隔符號參數 sep —— 自動評分報告")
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
        "unit": "4-2",
        "unit_title": "print() 分隔符號參數 sep",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_4_2.py",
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
auto_grade_unit_4_2()

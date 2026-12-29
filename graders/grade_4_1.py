# ==============================================================================
# 🧪 《PythAPCS123》單元 4-1：標準輸出 print() 基本語法 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_4_1.py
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
NOTEBOOK_FILE = "PythAPCS123_4-1_standard_output_print.ipynb"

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


def auto_grade_unit_4_1(env=None):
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
        "旗美廣播社", "社團口號貼紙", "數位名片",
        "小華有", "文具特賣", "長方形幾何計算器",
        "模範生資料", "計分板", "航海地圖座標",
        "冒險王國選單", "超市收銀機", "ASCII 藝術小圖形",
        "歡迎橫幅", "兩組公告訊息", "通關結算卡片",
    )

    def _chk_411_demo(_g):
        exp = "Hello, World!\n歡迎來到 Python 與 APCS 程式世界！\n你好，親愛的程式小勇士！\n"
        if _exact_demo_match(exp, name_hint=("demo_greet",)):
            return True, "已執行 4-1-1 範例：觀察 print() 基本文字輸出功能！"
        return False, "請先點擊 4-1-1 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_411_fill(_g):
        c = _find_work_cell("旗美廣播社", lambda x: "旗美廣播社早安" in x["unparsed"])
        if c is None:
            return False, "請在 4-1-1 填空題填入 print 並點擊播放鍵執行！"
        ok, out, _ns, calls = _run_cell(c["tree"])
        if ok and len(calls) >= 1 and out == "旗美廣播社早安，祝大家學習愉快！\n":
            return True, "字串輸出指令正確：print('旗美廣播社早安，祝大家學習愉快！')！"
        return False, "請確認使用 print() 精確輸出「旗美廣播社早安，祝大家學習愉快！」（勿多餘空白或空行）。"

    def _chk_411_prac(_g):
        c = _find_work_cell("社團口號貼紙", lambda x: "slogan" in x["top_names"])
        if c is None:
            return False, "找不到包含變數 slogan 的 4-1-1 練習題儲存格！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        sl = ns0.get("slogan")
        if not (ok0 and _is_str(sl) and len(sl.strip()) > 0 and len(calls0) == 1 and out0 == f"{sl}\n"):
            return False, "請宣告非空字串變數 slogan，並使用單一 print(slogan) 輸出其內容！"
        for val in ("APCS_Test_Alpha!", "Think twice, code once."):
            ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"slogan": val})
            if not (ok1 and len(calls1) == 1 and out1 == f"{val}\n"):
                return False, "請印出變數 slogan 的值，不要直接寫死固定字串！"
        return True, f"口號變數輸出正確：slogan={sl!r}！"

    def _chk_411_chal(_g):
        c = _find_work_cell("數位名片", lambda x: "my_motto" in x["top_names"])
        if c is None:
            return False, "找不到包含變數 my_motto 的 4-1-1 挑戰題儲存格！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        mt = ns0.get("my_motto")
        if not (ok0 and _is_str(mt) and len(mt.strip()) >= 2 and len(calls0) == 1 and out0 == f"{mt}\n"):
            return False, "請宣告變數 my_motto（至少 2 個字的字串座右銘），並以 print(my_motto) 輸出！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"my_motto": "永不放棄測試座右銘"})
        if not (ok1 and len(calls1) == 1 and out1 == "永不放棄測試座右銘\n"):
            return False, "請直接印出變數 my_motto，不要把文字寫死在 print() 中！"
        return True, f"數位名片座右銘輸出成功：my_motto={mt!r}！"

    def _chk_412_demo(_g):
        exp = "100\n3.14159\n100\n60\n3\n2\n5 + 3\n8\n"
        if _exact_demo_match(exp, comment_hint="輸出數值與即時算術"):
            return True, "已執行 4-1-2 範例：觀察 print() 數值與即時算術輸出！"
        return False, "請先點擊 4-1-2 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_412_fill(_g):
        c = _find_work_cell("小華有", lambda x: {"pckt_mny", "book_price", "bks_cnt"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到 4-1-2 填空題儲存格，請填入 - 與 * 並執行！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and _is_int(ns0.get("pckt_mny")) and _is_int(ns0.get("book_price")) and _is_int(ns0.get("bks_cnt"))
                and ns0["pckt_mny"] == 500 and ns0["book_price"] == 85 and ns0["bks_cnt"] == 3
                and len(calls0) == 1 and out0 == "245\n"):
            return False, "請確認 pckt_mny=500, book_price=85, bks_cnt=3 且輸出純整數 245！"
        for pm, bp, bc, exp in ((1000, 120, 4, "520\n"), (300, 45, 2, "210\n")):
            ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"pckt_mny": pm, "book_price": bp, "bks_cnt": bc})
            if not (ok1 and len(calls1) == 1 and out1 == exp):
                return False, "請使用變數與運算子 -、* 即時計算剩餘金額，勿直接寫死 245！"
        return True, "即時算術正確：500 - 85 * 3 = 245 元！"

    def _chk_412_prac(_g):
        c = _find_work_cell("文具特賣", lambda x: {"unit_price", "quantity"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 unit_price 與 quantity 的 4-1-2 練習題儲存格！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        up, q = ns0.get("unit_price"), ns0.get("quantity")
        if not (ok0 and _is_num(up) and _is_num(q) and len(calls0) == 1 and out0 == f"{up * q}\n"):
            return False, "請宣告數值變數 unit_price 與 quantity，並使用單一 print() 印出總花費！"
        for u, qty, exp in ((35, 4, "140\n"), (120, 3, "360\n"), (47, 6, "282\n")):
            ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"unit_price": u, "quantity": qty})
            if not (ok1 and len(calls1) == 1 and out1 == exp):
                return False, "請確認計算 unit_price * quantity 並輸出純整數結果（不可出現 .0 或多餘文字）。"
        return True, "文具總花費乘積計算正確！"

    def _chk_412_chal(_g):
        c = _find_work_cell("長方形幾何計算器", lambda x: {"length", "width"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 length 與 width 的 4-1-2 挑戰題儲存格！"
        def _verify_rect(overrides, exp_p, exp_a):
            ok, out, ns, calls = _run_cell(c["tree"], overrides)
            if not (ok and len(calls) == 2 and out.endswith("\n") and not out.endswith("\n\n")):
                return False, None
            for args, _kw in calls:
                for a in args:
                    if isinstance(a, (bool, float)):
                        return False, None
            lines = out[:-1].split("\n")
            if len(lines) != 2 or any(ln != ln.rstrip() for ln in lines):
                return False, None
            if not (_has_int_token(lines[0], exp_p) and _has_int_token(lines[1], exp_a)):
                return False, None
            if exp_p != exp_a and (_has_int_token(lines[0], exp_a) or _has_int_token(lines[1], exp_p)):
                return False, None
            return True, ns
        ok0, ns0 = _verify_rect(None, 50, 126)
        if not (ok0 and _is_int(ns0.get("length")) and _is_int(ns0.get("width")) and ns0["length"] == 18 and ns0["width"] == 7):
            return False, "請宣告純整數 length=18, width=7，並以兩次 print() 分別輸出純整數周長 50 與面積 126！"
        for l_val, w_val, ep, ea in ((13, 5, 36, 65), (20, 9, 58, 180)):
            ok1, _ = _verify_rect({"length": l_val, "width": w_val}, ep, ea)
            if not ok1:
                return False, "請以 length 與 width 動態計算純整數周長與面積，勿寫死 50 或 126！"
        return True, "花圃幾何計算正確：周長 50、面積 126！"

    def _chk_413_demo(_g):
        exp = "玩家姓名: Alex 最終得分: 98\n3 4 5\n蘋果 共 6 顆，總計 150 元\n"
        if _exact_demo_match(exp, name_hint=("demo_name", "demo_sc", "demo_sa041", "demo_sb041", "demo_sc3", "demo_i041", "demo_p041", "demo_c041")):
            return True, "已執行 4-1-3 範例：觀察逗號串聯多個項目輸出！"
        return False, "請先點擊 4-1-3 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_413_fill(_g):
        c = _find_work_cell("模範生資料", lambda x: {"seat_num", "stdn_nm", "award"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到 4-1-3 填空題儲存格，請填入半形逗號 , 並執行！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and len(calls0) == 1 and len(calls0[0][0]) == 5
                and _is_int(ns0.get("seat_num")) and ns0["seat_num"] == 12
                and ns0.get("stdn_nm") == "小美" and ns0.get("award") == "熱心服務獎"
                and out0 == "座號 12 小美 榮獲 熱心服務獎\n"):
            return False, "請使用半形逗號分隔 5 個引數，輸出「座號 12 小美 榮獲 熱心服務獎」！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"seat_num": 7, "stdn_nm": "大華", "award": "全勤獎"})
        if not (ok1 and len(calls1) == 1 and len(calls1[0][0]) == 5 and out1 == "座號 7 大華 榮獲 全勤獎\n"):
            return False, "請確認 print() 直接串聯變數 seat_num、stdn_nm、award，勿寫死輸出字串！"
        return True, "逗號串聯成功：'座號', 12, '小美', '榮獲', '熱心服務獎'！"

    def _chk_413_prac(_g):
        c = _find_work_cell("計分板", lambda x: {"team_a", "score_a", "team_b", "score_b"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 team_a, score_a, team_b, score_b 的 4-1-3 練習題儲存格！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(k in ns0 for k in ("team_a", "score_a", "team_b", "score_b")) and len(calls0) == 1):
            return False, "原格執行失敗或缺少變數，請先確認可直接無錯執行！"
        for ta, sa, tb, sb in (("勇士隊", 88, "公牛隊", 79), ("太陽隊", 105, "湖人隊", 102), ("老鷹隊", 73, "騎士隊", 91)):
            ok, out, _ns, calls = _run_cell(c["tree"], {"team_a": ta, "score_a": sa, "team_b": tb, "score_b": sb})
            if not (ok and len(calls) == 1 and len(calls[0][0]) == 4 and out == f"{ta} {sa} {tb} {sb}\n"):
                return False, "請使用單一 print(team_a, score_a, team_b, score_b) 以逗號串聯輸出！"
        return True, "比賽計分板各項目以逗號串聯印出正確！"

    def _chk_413_chal(_g):
        c = _find_work_cell("航海地圖座標", lambda x: {"x1", "y1", "x2", "y2"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 x1, y1, x2, y2 的 4-1-3 挑戰題儲存格！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(_is_int(ns0.get(k)) for k in ("x1", "y1", "x2", "y2"))
                and ns0["x1"] == 15 and ns0["y1"] == 20 and ns0["x2"] == 9 and ns0["y2"] == 12):
            return False, "請宣告純整數 x1=15, y1=20, x2=9, y2=12！"
        if not (len(calls0) == 1 and len(calls0[0][0]) >= 4 and out0.endswith("\n") and not out0.endswith("\n\n")):
            return False, "請使用單一 print() 以逗號串聯至少 4 個項目輸出單行結果！"
        ln0 = out0[:-1]
        if ln0 != ln0.rstrip() or not (_has_int_token(ln0, 15) and _has_int_token(ln0, 20) and _has_int_token(ln0, 14)):
            return False, "首次輸出須在同一行包含座標 15、20 與曼哈頓距離 14！"
        for ov, ex1, ey1, ed in (
            ({"x1": 2, "y1": 5, "x2": 9, "y2": 17}, 2, 5, 19),
            ({"x1": 25, "y1": 4, "x2": 10, "y2": 11}, 25, 4, 22),
        ):
            ok1, out1, _ns1, calls1 = _run_cell(c["tree"], ov)
            if not (ok1 and len(calls1) == 1 and len(calls1[0][0]) >= 4 and out1.endswith("\n") and not out1.endswith("\n\n")):
                return False, "動態測資執行失敗，請確認程式碼只用單一 print() 輸出！"
            ln1 = out1[:-1]
            if "-" in ln1 or not (_has_int_token(ln1, ex1) and _has_int_token(ln1, ey1) and _has_int_token(ln1, ed)):
                return False, "請使用 abs(x1 - x2) + abs(y1 - y2) 動態計算曼哈頓距離，勿漏掉 abs() 或寫死 14！"
        return True, "航海地圖座標與曼哈頓距離計算正確（距離 14 浬）！"

    def _chk_414_demo(_g):
        exp = "床前明月光，\n疑是地上霜。\n舉頭望明月，低頭思故鄉。\n【角色狀態】\n英雄名稱: 亞瑟王\n生命數值: 350\n魔力數值: 120\n"
        if _exact_demo_match(exp, name_hint=("demo_hr041", "demo_hp041", "demo_mp")):
            return True, "已執行 4-1-4 範例：觀察連續 print() 自動換行效果！"
        return False, "請先點擊 4-1-4 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_414_fill(_g):
        c = _find_work_cell("冒險王國選單", lambda x: "冒險王國選單" in x["unparsed"])
        if c is None:
            return False, "請在 4-1-4 填空題填入 print 函數並執行！"
        ok, out, _ns, calls = _run_cell(c["tree"])
        exp = "=== 冒險王國選單 ===\n1. 開始新遊戲\n2. 讀取存檔記錄\n3. 離開遊戲系統\n"
        if ok and len(calls) == 4 and out == exp:
            return True, "連續換行成功：分行輸出遊戲主畫面三項選單！"
        return False, "請確認使用恰好 4 次 print() 依序分行輸出標題與三項選單！"

    def _chk_414_prac(_g):
        c = _find_work_cell("超市收銀機", lambda x: {"item_name", "item_price", "discount"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 item_name, item_price, discount 的 4-1-4 練習題儲存格！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(k in ns0 for k in ("item_name", "item_price", "discount")) and len(calls0) == 3):
            return False, "原格執行失敗或缺少變數，請先確認可直接無錯執行！"
        for nm, pr, dc in (("巧克力餅乾", 45, "85折"), ("草莓鮮奶", 38, "9折"), ("氣泡水", 29, "75折")):
            ok, out, _ns, calls = _run_cell(c["tree"], {"item_name": nm, "item_price": pr, "discount": dc})
            if not (ok and len(calls) == 3 and out == f"{nm}\n{pr}\n{dc}\n"):
                return False, "請使用恰好 3 次 print() 分三行輸出 item_name、item_price、discount！"
        return True, "商品明細分三行輸出正確！"

    def _chk_414_chal(_g):
        c = _find_work_cell("ASCII 藝術小圖形", lambda x: "***" in x["unparsed"] or "*" in x["unparsed"])
        if c is None:
            return False, "找不到 4-1-4 挑戰題儲存格，請使用 3 次 print() 印出星號階梯！"
        ok, out, _ns, calls = _run_cell(c["tree"])
        if ok and len(calls) == 3 and out == "*\n**\n***\n":
            return True, "三層向右星號階梯輸出正確！"
        return False, "請使用恰好 3 次 print()，依序輸出 *、**、*** 三行（不可用單一 print 內含 \\n）。"

    def _chk_415_demo(_g):
        exp = (
            "【第一章：初入魔法森林】\n"
            "小勇士走進了幽暗的森林深處...\n"
            "\n"
            "【第二章：遇見智慧精靈】\n"
            "精靈問道：『小勇士，你準備好學習 Python 了嗎？』\n"
            "--- 購物明細 ---\n"
            "商品 A: 100 元\n"
            "商品 B: 250 元\n"
            "\n"
            "--- 總計結算 ---\n"
            "應付總額: 350 元\n"
        )
        if _exact_demo_match(exp, comment_hint="不帶引數的 print() 產生空行"):
            return True, "已執行 4-1-5 範例：觀察不帶引數的 print() 空白行排版！"
        return False, "請先點擊 4-1-5 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_415_fill(_g):
        c = _find_work_cell("歡迎橫幅", lambda x: "歡迎登入 APCS" in x["unparsed"])
        if c is None:
            return False, "請在 4-1-5 填空題填入不帶引數的 print() 並執行！"
        ok, out, _ns, calls = _run_cell(c["tree"])
        exp = "========================\n  歡迎登入 APCS 學習平台  \n========================\n\n系統狀態：所有服務運作正常。\n"
        if (ok and len(calls) == 5 and len(calls[3][0]) == 0
                and calls[3][1].get("end", "\n") == "\n" and out == exp):
            return True, "空行排版成功：print() 不帶引數產生乾淨間隔！"
        return False, "請確認共 5 次 print()，第 4 次為不帶引數的 print() 產生空白行！"

    def _chk_415_prac(_g):
        c = _find_work_cell("兩組公告訊息", lambda x: {"msg_top", "msg_bottom"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 msg_top 與 msg_bottom 的 4-1-5 練習題儲存格！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(k in ns0 for k in ("msg_top", "msg_bottom")) and len(calls0) == 3):
            return False, "原格執行失敗或缺少變數，請先確認可直接無錯執行！"
        cases = (
            ("上午公告：今日圖書館開放至 17:00。", "下午公告：明日全校大掃除。"),
            ("Step 1: 備妥材料。", "Step 2: 開始烘焙。"),
            ("甲公告", "乙公告"),
        )
        for top, bot in cases:
            ok, out, _ns, calls = _run_cell(c["tree"], {"msg_top": top, "msg_bottom": bot})
            if not (ok and len(calls) == 3 and len(calls[1][0]) == 0
                    and calls[1][1].get("end", "\n") == "\n" and out == f"{top}\n\n{bot}\n"):
                return False, "請使用 3 次 print()：印 msg_top、空 print()、印 msg_bottom！"
        return True, "兩組公告與空行間隔輸出正確！"

    def _chk_415_chal(_g):
        c = _find_work_cell("通關結算卡片", lambda x: "通關" in x["unparsed"] or "4-1" in x["unparsed"])
        if c is None:
            return False, "找不到 4-1-5 挑戰題儲存格，請撰寫通關結算卡片！"
        ok, out, _ns, calls = _run_cell(c["tree"])
        if not (ok and len(calls) >= 4 and out.endswith("\n") and not out.endswith("\n\n")):
            return False, "請使用至少 4 次 print() 輸出段落分明的通關卡片（結尾不可有多餘空行）！"
        blank_indices = [i for i, (args, kw) in enumerate(calls) if len(args) == 0 and kw.get("end", "\n") == "\n"]
        if not any(0 < idx < len(calls) - 1 for idx in blank_indices):
            return False, "請在兩段內容之間插入至少一次不帶引數的 print() 產生空白行！"
        lines = out[:-1].split("\n")
        if any(ln != ln.rstrip() for ln in lines):
            return False, "輸出行末不可包含多餘空白！"
        has_deco = any("====" in ln for ln in lines)
        has_title = any(("通關" in ln or "4-1" in ln) for ln in lines)
        mid_blanks = [i for i, ln in enumerate(lines) if ln == "" and 0 < i < len(lines) - 1]
        if not (has_deco and has_title and mid_blanks):
            return False, "請確認卡片含 ==== 裝飾線、通關/4-1 標題，且中間有空行分隔前後段落！"
        return True, "通關結算卡片版面輸出成功！"

    test_cases = [
        # 4-1-1 (20 分)
        ("4-1-1", "範例題", "執行範例：基本文字輸出 (demo_greet)", 5, ("demo_greet",), _chk_411_demo),
        ("4-1-1", "填空題", "print() 字串輸出廣播歡迎語", 5, (), _chk_411_fill),
        ("4-1-1", "練習題", "社團口號變數宣告與輸出 (slogan)", 5, ("slogan",), _chk_411_prac),
        ("4-1-1", "挑戰題", "數位名片座右銘變數與輸出 (my_motto)", 5, ("my_motto",), _chk_411_chal),
        # 4-1-2 (20 分)
        ("4-1-2", "範例題", "執行範例：數值與即時算術輸出", 5, (), _chk_412_demo),
        ("4-1-2", "填空題", "即時算術計算剩餘金額 (245)", 5, ("pckt_mny", "book_price", "bks_cnt"), _chk_412_fill),
        ("4-1-2", "練習題", "文具特賣單價與數量乘積計算", 5, ("unit_price", "quantity"), _chk_412_prac),
        ("4-1-2", "挑戰題", "花圃矩形周長與面積純整數輸出 (length, width)", 5, ("length", "width"), _chk_412_chal),
        # 4-1-3 (20 分)
        ("4-1-3", "範例題", "執行範例：逗號串聯多個項目", 5, ("demo_name", "demo_sc", "demo_sa041", "demo_sb041", "demo_sc3", "demo_i041", "demo_p041", "demo_c041"), _chk_413_demo),
        ("4-1-3", "填空題", "逗號串聯模範生資料 (seat_num, stdn_nm, award)", 5, ("seat_num", "stdn_nm", "award"), _chk_413_fill),
        ("4-1-3", "練習題", "計分板兩隊名稱與比分", 5, ("team_a", "score_a", "team_b", "score_b"), _chk_413_prac),
        ("4-1-3", "挑戰題", "海圖座標與曼哈頓距離串聯輸出", 5, ("x1", "y1", "x2", "y2"), _chk_413_chal),
        # 4-1-4 (20 分)
        ("4-1-4", "範例題", "執行範例：連續 print() 自動換行", 5, ("demo_hr041", "demo_hp041", "demo_mp"), _chk_414_demo),
        ("4-1-4", "填空題", "連續 print() 垂直輸出遊戲選單", 5, (), _chk_414_fill),
        ("4-1-4", "練習題", "商品明細分三行輸出 (item_name, item_price, discount)", 5, ("item_name", "item_price", "discount"), _chk_414_prac),
        ("4-1-4", "挑戰題", "三層星號階梯圖案 ASCII 輸出 (*, **, ***)", 5, (), _chk_414_chal),
        # 4-1-5 (20 分)
        ("4-1-5", "範例題", "執行範例：不帶引數的 print() 空行排版", 5, (), _chk_415_demo),
        ("4-1-5", "填空題", "不帶引數的 print() 空白行排版", 5, (), _chk_415_fill),
        ("4-1-5", "練習題", "兩組公告訊息與中間空行分隔 (msg_top, msg_bottom)", 5, ("msg_top", "msg_bottom"), _chk_415_prac),
        ("4-1-5", "挑戰題", "通關結算卡片視覺排版輸出", 5, (), _chk_415_chal),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 print() 標準輸出，逗號串聯與空白行排版無懈可擊！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，print() 基本語法與版面分行邏輯清晰！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 4-1：標準輸出 print() 基本語法 —— 自動評分報告")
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
        "unit": "4-1",
        "unit_title": "標準輸出 print() 基本語法",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_4_1.py",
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
auto_grade_unit_4_1()

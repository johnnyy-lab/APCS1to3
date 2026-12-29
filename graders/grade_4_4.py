# ==============================================================================
# 🧪 《PythAPCS123》單元 4-4：變數與運算式綜合輸出 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_4_4.py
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
NOTEBOOK_FILE = "PythAPCS123_4-4_variable_and_expression_output.ipynb"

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


def auto_grade_unit_4_4(env=None):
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
        "旗美天文觀測站", "校慶田徑賽", "深空探測船",
        "特大披薩", "幾何數學小幫手", "兼職打工薪資",
        "即時氣溫與舒適度", "智慧運動手錶", "暴擊戰鬥日誌",
        "自動方程式產生器", "工廠包裝生產線", "畢氏定理斜邊長度推導",
        "段考成績分析卡", "幾何工程分析儀", "夏月用電計費儀表板",
    )

    def _chk_441_demo(_g):
        exp = (
            "【角色資料卡】\n"
            "冒險者名稱： 亞瑟勇者\n"
            "角色等級： 15\n"
            "目前生命值： 350\n"
            "持有金幣： 1280\n"
            "狀態摘要： 亞瑟勇者 等級為 15 級，攜帶 1280 枚金幣。\n"
        )
        if _exact_demo_match(exp, name_hint=("demo_plrnm", "demo_level", "demo_hp044", "demo_gld")):
            return True, "已執行 4-4-1 範例：觀察字串標籤與變數混合輸出！"
        return False, "請先點擊 4-4-1 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_441_fill(_g):
        c = _find_work_cell("旗美天文觀測站", lambda x: {"star_name", "magnitude"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到 4-4-1 填空題儲存格，請填入 star_name 與 magnitude 並執行！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and len(calls0) == 2 and ns0.get("star_name") == "天狼星" and ns0.get("magnitude") == -1.46
                and out0 == "【觀測日誌】目標恆星： 天狼星\n【儀器數據】視星等數值： -1.46\n"):
            return False, "請依序填入變數 star_name 與 magnitude 輸出天體日誌！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"star_name": "織女星", "magnitude": 0.03})
        if not (ok1 and len(calls1) == 2 and out1 == "【觀測日誌】目標恆星： 織女星\n【儀器數據】視星等數值： 0.03\n"):
            return False, "請勿將天狼星或 -1.46 寫成字串常數！"
        return True, "字串標籤與變數填寫正確：成功輸出恆星名稱與視星等！"

    def _chk_441_prac(_g):
        c = _find_work_cell("校慶田徑賽", lambda x: {"athlete", "event", "sc044"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 athlete, event, sc044 的 4-4-1 練習題儲存格！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(k in ns0 for k in ("athlete", "event", "sc044")) and len(calls0) == 1):
            return False, "原格執行失敗或缺少變數，請先確認可直接無錯執行！"
        for a, e, sc in (("林小華", "跳遠", 5.82), ("張大同", "鉛球", 12.45), ("陳小明", "百米", 11.2)):
            ok, out, _ns, calls = _run_cell(c["tree"], {"athlete": a, "event": e, "sc044": sc})
            if not (ok and len(calls) == 1 and len(calls[0][0]) >= 6
                    and out == f"選手： {a} 項目： {e} 成績： {sc} 公尺\n"):
                return False, "請用單一 print() 混合輸出「選手： 姓名 項目： 項目名稱 成績： 數值 公尺」！"
        return True, "選手成績單行混合輸出成功！"

    def _chk_441_chal(_g):
        c = _find_work_cell("深空探測船", lambda x: {"probe_name", "distance_au", "battery_pct"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 probe_name, distance_au, battery_pct 的 4-4-1 挑戰題儲存格！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        p0, d0, b0 = ns0.get("probe_name"), ns0.get("distance_au"), ns0.get("battery_pct")
        if not (ok0 and _is_str(p0) and len(p0.strip()) > 0 and _is_int(d0) and _is_int(b0) and len(calls0) == 2
                and out0 == f">> 探測船狀態代號： {p0} (通訊正常)\n>> 目前距地： {d0} AU ， 剩餘電量： {b0} %\n"):
            return False, "請宣告字串 probe_name 與純整數 distance_au、battery_pct，並依題幹兩行格式輸出！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"probe_name": "火星號", "distance_au": 85, "battery_pct": 64})
        if not (ok1 and len(calls1) == 2
                and out1 == ">> 探測船狀態代號： 火星號 (通訊正常)\n>> 目前距地： 85 AU ， 剩餘電量： 64 %\n"):
            return False, "請直接嵌入變數，勿將輸出文字寫死！"
        return True, "探測船狀態代號與距地數據排版輸出成功！"

    def _chk_442_demo(_g):
        exp = (
            "長方形長度： 12 ，寬度： 8\n"
            "面積即時運算結果： 96 平方公分\n"
            "周長即時運算結果： 40 公分\n"
            "每位小朋友分得： 8 顆糖果\n"
            "最後剩下未分完： 3 顆糖果\n"
            "兩位同學最高分為： 92 分\n"
            "兩位同學分數相差： 7 分\n"
        )
        if _exact_demo_match(exp, name_hint=("demo_l044", "demo_width", "demo_c044", "demo_kds", "demo_sc044", "demo_sc_B")):
            return True, "已執行 4-4-2 範例：觀察 print() 即時運算求值！"
        return False, "請先點擊 4-4-2 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_442_fill(_g):
        c = _find_work_cell("特大披薩", lambda x: {"tot_slcs", "friends"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到 4-4-2 填空題儲存格，請填入 // 與 % 並執行！"
        if not (_has_op_in_print_args(c["tree"], (ast.FloorDiv,)) and _has_op_in_print_args(c["tree"], (ast.Mod,))):
            return False, "請在 print() 引數中直接使用 // 整除與 % 取餘數運算子！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and _is_int(ns0.get("tot_slcs")) and ns0["tot_slcs"] == 26 and _is_int(ns0.get("friends")) and ns0["friends"] == 4 and len(calls0) == 2):
            return False, "原格執行失敗或預設變數遭更動，請確認 tot_slcs=26、friends=4！"
        for ts, fr in ((26, 4), (37, 5), (19, 6)):
            ok, out, _ns, calls = _run_cell(c["tree"], {"tot_slcs": ts, "friends": fr})
            exp = f"每人可分得片數： {ts // fr} 片\n盤中剩餘片數： {ts % fr} 片\n"
            if not (ok and len(calls) == 2 and out == exp):
                return False, "請確認兩行 print() 正確計算並輸出商數與餘數！"
        return True, "即時運算填寫正確：成功使用 // 整除與 % 取餘數！"

    def _chk_442_prac(_g):
        c = _find_work_cell("幾何數學小幫手", lambda x: "r" in x["top_names"])
        if c is None:
            return False, "找不到包含半徑 r 的 4-4-2 練習題儲存格！"
        if not _has_op_in_print_args(c["tree"], (ast.Mult,)):
            return False, "請在 print() 引數中直接進行乘法即時運算！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and _is_num(ns0.get("r")) and len(calls0) == 2):
            return False, "原格執行失敗或缺少半徑 r，請先確認可直接無錯執行！"
        for rv in (5, 10, 7):
            ok, out, _ns, calls = _run_cell(c["tree"], {"r": rv})
            if not (ok and len(calls) == 2 and out.endswith("\n") and not out.endswith("\n\n")):
                return False, "請使用兩次 print() 分別輸出圓周長與圓面積！"
            lines = out[:-1].split("\n")
            if len(lines) != 2 or any(ln != ln.rstrip() for ln in lines):
                return False, "輸出須恰好為兩行且行末不可有多餘空白！"
            p1, p2 = f"半徑 {rv} 的圓周長約為： ", f"半徑 {rv} 的圓面積約為： "
            if not (lines[0].startswith(p1) and lines[1].startswith(p2)):
                return False, f"請依照格式輸出「半徑 {rv} 的圓周長約為： ...」與「半徑 {rv} 的圓面積約為： ...」！"
            try:
                got_c = float(lines[0][len(p1):])
                got_a = float(lines[1][len(p2):])
            except ValueError:
                return False, "冒號後請直接印出圓周長與圓面積數值！"
            exp_c, exp_a = 2 * 3.14 * rv, 3.14 * (rv ** 2)
            ok_c = abs(got_c - exp_c) < 1e-6 or abs(got_c - round(exp_c, 1)) < 1e-6
            ok_a = abs(got_a - exp_a) < 1e-6 or abs(got_a - round(exp_a, 1)) < 1e-6
            if not (ok_c and ok_a):
                return False, "圓周長或圓面積計算結果不正確（圓周率請取 3.14）！"
        return True, "圓幾何數值即時計算輸出成功！"

    def _chk_442_chal(_g):
        c = _find_work_cell("兼職打工薪資", lambda x: {"hourly_wage", "normal_hours", "overtime_hours"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 hourly_wage, normal_hours, overtime_hours 的 4-4-2 挑戰題儲存格！"
        if not (_has_op_in_print_args(c["tree"], (ast.Mult,)) and _has_op_in_print_args(c["tree"], (ast.Add,))):
            return False, "請在 print() 引數中直接進行乘法與加法即時運算！"
        def _verify_wage(overrides, w1, w2, w3):
            ok, out, ns, calls = _run_cell(c["tree"], overrides)
            if not (ok and len(calls) == 3 and out.endswith("\n") and not out.endswith("\n\n")):
                return False, None
            lines = out[:-1].split("\n")
            if len(lines) != 3 or any(ln != ln.rstrip() for ln in lines):
                return False, None
            for ln, exp_v in zip(lines, (w1, w2, w3)):
                nums = _extract_numbers(ln)
                if not any(abs(v - exp_v) < 1e-6 for v in nums):
                    return False, None
            return True, ns
        ok0, ns0 = _verify_wage(None, 7600, 2280, 9880)
        if not (ok0 and all(_is_int(ns0.get(k)) for k in ("hourly_wage", "normal_hours", "overtime_hours"))
                and ns0["hourly_wage"] == 190 and ns0["normal_hours"] == 40 and ns0["overtime_hours"] == 8):
            return False, "請建立純整數 hourly_wage=190, normal_hours=40, overtime_hours=8，並於 3 行 print() 中分別算出 7600、2280、9880！"
        ok1, _ = _verify_wage({"hourly_wage": 200, "normal_hours": 30, "overtime_hours": 5}, 6000, 1500, 7500)
        if not ok1:
            return False, "請用變數直接計算平日工資、加班工資與總收入，勿寫死數值！"
        return True, "工資計算邏輯與優先權運算正確！"

    def _chk_443_demo(_g):
        exp = (
            "【未使用 sep 的效果】\n"
            "得分： 100 分，名次：第 1 名\n"
            "座標點：( 15 , 28 )\n"
            "-----------------------------------\n"
            "【使用 sep='' 的完美效果】\n"
            "得分：100分，名次：第1名\n"
            "座標點：(15, 28)\n"
            "全館大特價：NT$450元！\n"
        )
        if _exact_demo_match(exp, name_hint=("demo_s0444", "demo_rank", "demo_x044", "demo_y044", "demo_p044")):
            return True, "已執行 4-4-3 範例：觀察 sep='' 無縫貼合單位！"
        return False, "請先點擊 4-4-3 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_443_fill(_g):
        c = _find_work_cell("即時氣溫與舒適度", lambda x: {"city", "temp044", "humidity"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到 4-4-3 填空題儲存格，請填入 sep='' 並執行！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and len(calls0) == 1 and len(calls0[0][0]) >= 5 and calls0[0][1].get("sep") == ""
                and ns0.get("city") == "高雄市" and out0 == "高雄市目前氣溫為28°C，濕度65%，體感舒適。\n"):
            return False, "請使用 sep='' 無縫輸出「高雄市目前氣溫為28°C，濕度65%，體感舒適。」！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"city": "台南市", "temp044": 31, "humidity": 72})
        if not (ok1 and len(calls1) == 1 and calls1[0][1].get("sep") == ""
                and out1 == "台南市目前氣溫為31°C，濕度72%，體感舒適。\n"):
            return False, "請直接印出變數 city, temp044, humidity！"
        return True, "字詞無縫貼合設定正確：sep=''！"

    def _chk_443_prac(_g):
        c = _find_work_cell("智慧運動手錶", lambda x: {"km", "mins", "secs"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 km, mins, secs 的 4-4-3 練習題儲存格！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(k in ns0 for k in ("km", "mins", "secs")) and len(calls0) == 2):
            return False, "原格執行失敗或缺少變數，請先確認可直接無錯執行！"
        for km, mn, sc in ((10.5, 52, 18), (42.195, 210, 45), (5.2, 27, 9)):
            ok, out, _ns, calls = _run_cell(c["tree"], {"km": km, "mins": mn, "secs": sc})
            exp = f"總跑步距離：{km}公里\n總耗費時間：{mn}分{sc}秒\n"
            if not (ok and len(calls) == 2 and all(kw.get("sep") == "" and len(args) >= 3 for args, kw in calls) and out == exp):
                return False, "請使用兩次 print() 搭配 sep='' 無縫貼合輸出距離與時間！"
        return True, "運動報告單位貼合成功！"

    def _chk_443_chal(_g):
        c = _find_work_cell("暴擊戰鬥日誌", lambda x: {"attacker", "skill", "base_damage", "multiplier"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 attacker, skill, base_damage, multiplier 的 4-4-3 挑戰題儲存格！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and ns0.get("attacker") == "炎魔戰士" and ns0.get("skill") == "滅世烈焰"
                and _is_int(ns0.get("base_damage")) and ns0["base_damage"] == 420
                and _is_int(ns0.get("multiplier")) and ns0["multiplier"] == 3
                and len(calls0) == 1 and len(calls0[0][0]) >= 5 and calls0[0][1].get("sep") == ""
                and out0 == "[戰鬥戰報]炎魔戰士發動了滅世烈焰，造成1260點暴擊傷害！(傷害翻倍3倍)\n"):
            return False, "請建立指定戰鬥變數並以單一 print(..., sep='') 輸出指定戰報格式！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"attacker": "冰霜法師", "skill": "極光箭", "base_damage": 150, "multiplier": 4})
        if not (ok1 and len(calls1) == 1 and calls1[0][1].get("sep") == ""
                and out1 == "[戰鬥戰報]冰霜法師發動了極光箭，造成600點暴擊傷害！(傷害翻倍4倍)\n"):
            return False, "請使用 base_damage * multiplier 動態計算暴擊傷害，勿寫死 1260！"
        return True, "暴擊戰鬥日誌無縫輸出成功！"

    def _chk_444_demo(_g):
        exp = (
            "數學計算題： 15 + 27 = 42 (正確解答)\n"
            "【數值演變歷程】 10 -> 20 -> 25 (最終結果)\n"
            "直角三角形底= 12 高= 5 -> 面積為： 30.0 平方公分\n"
        )
        if _exact_demo_match(exp, name_hint=("demo_a", "demo_b", "demo_n044", "demo_bs", "demo_h044")):
            return True, "已執行 4-4-4 範例：觀察 end 參數建構連貫算式！"
        return False, "請先點擊 4-4-4 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_444_fill(_g):
        c = _find_work_cell("自動方程式產生器", lambda x: {"nm1", "nm2", "nm3"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到 4-4-4 填空題儲存格，請填入 end=' ' 並執行！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and _is_int(ns0.get("nm1")) and ns0["nm1"] == 3 and _is_int(ns0.get("nm2")) and ns0["nm2"] == 4 and _is_int(ns0.get("nm3")) and ns0["nm3"] == 5 and len(calls0) == 2):
            return False, "原格執行失敗或預設變數遭更動，請確認 nm1=3, nm2=4, nm3=5！"
        for a, b, d in ((3, 4, 5), (2, 7, 9)):
            ok, out, _ns, calls = _run_cell(c["tree"], {"nm1": a, "nm2": b, "nm3": d})
            exp = f"算式 {a} * {b} * {d} = {a * b * d} (乘積結果)\n"
            if not (ok and len(calls) == 2 and calls[0][1].get("end") == " " and out == exp):
                return False, "請確認第一次 print() 設定 end=' ' 接續印出連乘結果！"
        return True, "算式接續設定正確：end=' '！"

    def _chk_444_prac(_g):
        c = _find_work_cell("工廠包裝生產線", lambda x: {"candies", "box"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 candies 與 box 的 4-4-4 練習題儲存格！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(k in ns0 for k in ("candies", "box")) and len(calls0) == 2):
            return False, "原格執行失敗或缺少變數，請先確認可直接無錯執行！"
        for cd, bx in ((47, 6), (100, 8), (73, 9)):
            ok, out, _ns, calls = _run_cell(c["tree"], {"candies": cd, "box": bx})
            exp = f"{cd} 顆糖果每 {bx} 顆裝一盒，共可裝滿： {cd // bx} 盒，剩下： {cd % bx} 顆。\n"
            if not (ok and len(calls) == 2 and calls[0][1].get("end") == " " and out == exp):
                return False, "請分兩次 print() 且第一次設定 end=' '，精確輸出商數與餘數！"
        return True, "糖果盒裝連貫輸出成功！"

    def _chk_444_chal(_g):
        c = _find_work_cell("畢氏定理斜邊長度推導", lambda x: {"leg_a", "leg_b"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 leg_a 與 leg_b 的 4-4-4 挑戰題儲存格！"
        def _verify_pyth(overrides, la, lb, sq, hyp):
            ok, out, ns, calls = _run_cell(c["tree"], overrides)
            if not (ok and len(calls) == 3 and calls[0][1].get("end") == " -> " and calls[1][1].get("end") == " = "
                    and out.endswith("\n") and out.count("\n") == 1):
                return False, None
            ln = out[:-1]
            if ln != ln.rstrip():
                return False, None
            if " -> " not in ln or " = " not in ln:
                return False, None
            p0, rest = ln.split(" -> ", 1)
            if " = " not in rest:
                return False, None
            p1, p2 = rest.split(" = ", 1)
            if not (_has_int_token(p0, la) and _has_int_token(p0, lb)):
                return False, None
            if not _has_int_token(p1, sq):
                return False, None
            if not any(abs(v - hyp) < 1e-6 for v in _extract_numbers(p2)):
                return False, None
            return True, ns
        ok0, ns0 = _verify_pyth(None, 6, 8, 100, 10.0)
        if not (ok0 and _is_int(ns0.get("leg_a")) and _is_int(ns0.get("leg_b")) and ns0["leg_a"] == 6 and ns0["leg_b"] == 8):
            return False, "請宣告純整數 leg_a=6, leg_b=8，並以 3 次 print()（end=' -> ' 與 end=' = '）輸出畢氏定理推導！"
        for la, lb, sq, hyp in ((3, 4, 25, 5.0), (5, 12, 169, 13.0)):
            ok1, _ = _verify_pyth({"leg_a": la, "leg_b": lb}, la, lb, sq, hyp)
            if not ok1:
                return False, "請動態計算 leg_a**2 + leg_b**2 與斜邊長度，勿寫死 100 或 10.0！"
        return True, "畢氏定理推導歷程組裝完成！"

    def _chk_445_demo(_g):
        exp = (
            "====================================\n"
            "        旗美精緻烘焙坊 結帳收據        \n"
            "====================================\n"
            "購買品項：特級草莓蛋糕\n"
            "單價：NT$120 | 購買數量：3 個\n"
            "商品小計：NT$360 元\n"
            "優惠券折抵：-NT$50 元\n"
            "------------------------------------\n"
            "實付總計：NT$310 元 (平均單件NT$103.3元)\n"
            "====================================\n"
        )
        if _exact_demo_match(exp, name_hint=("demo_itmnm", "demo_prc6", "demo_qntt", "demo_cpn", "demo_sbtt", "demo_ftot")):
            return True, "已執行 4-4-5 範例：觀察綜合儀表板排版！"
        return False, "請先點擊 4-4-5 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_445_fill(_g):
        c = _find_work_cell("段考成績分析卡", lambda x: {"name", "chns", "engl", "mth", "tot"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到 4-4-5 填空題儲存格，請填入 round 與 max 並執行！"
        if not (_has_call_in_print_args(c["tree"], "round") and _has_call_in_print_args(c["tree"], "max")):
            return False, "請在 print() 中呼叫內建函數 round 與 max！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and ns0.get("name") == "王小美" and _is_int(ns0.get("chns")) and ns0["chns"] == 92
                and _is_int(ns0.get("engl")) and ns0["engl"] == 88 and _is_int(ns0.get("mth")) and ns0["mth"] == 95
                and len(calls0) == 7):
            return False, "原格執行失敗或預設變數遭更動，請先確認可直接無錯執行！"
        for nm, ch, en, mt in (("王小美", 92, 88, 95), ("林小華", 71, 86, 80), ("陳大同", 94, 82, 81)):
            ok, out, _ns, calls = _run_cell(c["tree"], {"name": nm, "chns": ch, "engl": en, "mth": mt})
            tt = ch + en + mt
            exp = (
                "【學生段考成績單】\n"
                f"學生姓名：{nm}\n"
                f"三科成績：國文 {ch} 分、英文 {en} 分、數學 {mt} 分\n"
                "----------------------------------------\n"
                f"總分：{tt} 分\n"
                f"平均分數：{round(tt / 3, 1)} 分\n"
                f"最佳優勢單科最高分：{max(ch, en, mt)} 分\n"
            )
            if not (ok and len(calls) == 7 and out == exp):
                return False, "請確認使用 round(tot / 3, 1) 與 max(chns, engl, mth) 輸出完整 7 行成績單！"
        return True, "內建函數填寫正確：round 與 max！"

    def _chk_445_prac(_g):
        c = _find_work_cell("幾何工程分析儀", lambda x: {"side_a", "side_b"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 side_a 與 side_b 的 4-4-5 練習題儲存格！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(k in ns0 for k in ("side_a", "side_b")) and len(calls0) == 2):
            return False, "原格執行失敗或缺少變數，請先確認可直接無錯執行！"
        for sa, sb in ((9, 12), (5, 12), (3, 4)):
            ok, out, _ns, calls = _run_cell(c["tree"], {"side_a": sa, "side_b": sb})
            hyp = (sa ** 2 + sb ** 2) ** 0.5
            perim = sa + sb + hyp
            area = sa * sb / 2
            exp = (
                f"直角三角形兩股：{sa}公分與{sb}公分，斜邊為：{hyp}公分\n"
                f"周長：{perim}公分，面積：{area}平方公分\n"
            )
            if not (ok and len(calls) == 2 and all(kw.get("sep") == "" and len(args) >= 5 for args, kw in calls) and out == exp):
                return False, "請使用兩次 print() 搭配 sep='' 精確輸出兩行直角三角形幾何報告！"
        return True, "幾何工程分析儀輸出成功！"

    def _chk_445_chal(_g):
        c = _find_work_cell("夏月用電計費儀表板", lambda x: {"billing_month", "kwh_used", "rate_per_kwh", "base_fee"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 billing_month, kwh_used, rate_per_kwh, base_fee 的 4-4-5 挑戰題儲存格！"
        if not (_has_op_in_print_args(c["tree"], (ast.Mult,)) and _has_op_in_print_args(c["tree"], (ast.Add,))):
            return False, "請在 print() 內部直接進行乘法與加法計算流動電費與應繳總額！"
        def _verify_bill(overrides, mo, kwh, rate, energy, total, forbidden=()):
            ok, out, ns, calls = _run_cell(c["tree"], overrides)
            if not (ok and out.endswith("\n") and not out.endswith("\n\n")):
                return False, None
            if not any(kw.get("sep") == "" and len(args) >= 2 for args, kw in calls):
                return False, None
            lines = out[:-1].split("\n")
            if any(ln != ln.rstrip() for ln in lines):
                return False, None
            deco_cnt = sum(1 for ln in lines if "==============================" in ln)
            has_title = any((f"{mo}月份" in ln and "電費通知單" in ln) for ln in lines)
            content_lines = [
                ln for ln in lines
                if ln.strip() and "==============================" not in ln and "電費通知單" not in ln
            ]
            if deco_cnt < 2 or not has_title or len(content_lines) < 2:
                return False, None
            nums = _extract_numbers(out)
            for req in (kwh, rate, energy, total):
                if not any(abs(v - req) < 1e-6 for v in nums):
                    return False, None
            for fb in forbidden:
                if any(abs(v - fb) < 1e-6 for v in nums):
                    return False, None
            return True, ns
        ok0, ns0 = _verify_bill(None, 7, 350, 3.5, 1225, 1325)
        if not (ok0 and _is_int(ns0.get("billing_month")) and ns0["billing_month"] == 7
                and _is_int(ns0.get("kwh_used")) and ns0["kwh_used"] == 350
                and _is_num(ns0.get("rate_per_kwh")) and ns0["rate_per_kwh"] == 3.5
                and _is_int(ns0.get("base_fee")) and ns0["base_fee"] == 100):
            return False, "請建立指定變數，包含兩條 30 個 = 飾線、標題「電費通知單」、sep='' 貼合單位與即時計算流動電費(1225)及總額(1325)！"
        ok1, _ = _verify_bill({"billing_month": 8, "kwh_used": 200, "rate_per_kwh": 4.0, "base_fee": 150}, 8, 200, 4.0, 800, 950, forbidden=(1225, 1325))
        if not ok1:
            return False, "請動態計算流動電費與應繳總額，勿寫死 1225 或 1325！"
        return True, "電費帳單儀表板排版與計算完成！"

    test_cases = [
        # 4-4-1 (20 分)
        ("4-4-1", "範例題", "執行範例：字串標籤與變數混合輸出", 5, ("demo_plrnm", "demo_level", "demo_hp044", "demo_gld"), _chk_441_demo),
        ("4-4-1", "填空題", "天體日誌與視星等數值混合輸出", 5, ("star_name", "magnitude"), _chk_441_fill),
        ("4-4-1", "練習題", "校慶田徑賽選手成績看板", 5, ("athlete", "event", "sc044"), _chk_441_prac),
        ("4-4-1", "挑戰題", "深空探測船監控儀表板", 5, ("probe_name", "distance_au", "battery_pct"), _chk_441_chal),
        # 4-4-2 (20 分)
        ("4-4-2", "範例題", "執行範例：print() 即時運算求值", 5, ("demo_l044", "demo_width", "demo_c044", "demo_kds", "demo_sc044", "demo_sc_B"), _chk_442_demo),
        ("4-4-2", "填空題", "披薩平分整除與取餘數即時運算", 5, ("tot_slcs", "friends"), _chk_442_fill),
        ("4-4-2", "練習題", "圓周長與圓面積即時運算輸出 (r)", 5, ("r",), _chk_442_prac),
        ("4-4-2", "挑戰題", "打工薪資即時計算系統", 5, ("hourly_wage", "normal_hours", "overtime_hours"), _chk_442_chal),
        # 4-4-3 (20 分)
        ("4-4-3", "範例題", "執行範例：sep='' 無縫貼合中文字詞與單位", 5, ("demo_s0444", "demo_rank", "demo_x044", "demo_y044", "demo_p044"), _chk_443_demo),
        ("4-4-3", "填空題", "氣溫與濕度無縫貼合 (sep='')", 5, ("city", "temp044", "humidity"), _chk_443_fill),
        ("4-4-3", "練習題", "跑步距離與時間單位無縫貼合", 5, ("km", "mins", "secs"), _chk_443_prac),
        ("4-4-3", "挑戰題", "暴擊戰鬥日誌現場無縫算式", 5, ("attacker", "skill", "base_damage", "multiplier"), _chk_443_chal),
        # 4-4-4 (20 分)
        ("4-4-4", "範例題", "執行範例：end 參數建構連貫算式", 5, ("demo_a", "demo_b", "demo_n044", "demo_bs", "demo_h044"), _chk_444_demo),
        ("4-4-4", "填空題", "連乘算式不換行留空格 (end=' ')", 5, ("nm1", "nm2", "nm3"), _chk_444_fill),
        ("4-4-4", "練習題", "糖果盒裝商數餘數單行連貫接續", 5, ("candies", "box"), _chk_444_prac),
        ("4-4-4", "挑戰題", "畢氏定理斜邊推導歷程單行組裝", 5, ("leg_a", "leg_b"), _chk_444_chal),
        # 4-4-5 (20 分)
        ("4-4-5", "範例題", "執行範例：綜合儀表板排版（電子結帳收據）", 5, ("demo_itmnm", "demo_prc6", "demo_qntt", "demo_cpn", "demo_sbtt", "demo_ftot"), _chk_445_demo),
        ("4-4-5", "填空題", "成績單內建函數 round 與 max", 5, ("name", "chns", "engl", "mth", "tot"), _chk_445_fill),
        ("4-4-5", "練習題", "直角三角形幾何分析儀全能排版", 5, ("side_a", "side_b"), _chk_445_prac),
        ("4-4-5", "挑戰題", "智慧家庭夏月用電計費儀表板", 5, ("billing_month", "kwh_used", "rate_per_kwh", "base_fee"), _chk_445_chal),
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
        badge = "🏆 滿分榮譽大師（王者金牌 🥇）—— 恭喜完美融合變數、即時運算、sep 與 end！"
    elif total_score >= 80:
        badge = "🥈 卓越進階工程師（銀牌徽章 🥈）—— 表現相當亮眼，只差一點點就滿分囉！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 4-4：變數與運算式綜合輸出 —— 自動評分報告")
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
        "unit": "4-4",
        "unit_title": "變數與運算式綜合輸出",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_4_4.py",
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
auto_grade_unit_4_4()

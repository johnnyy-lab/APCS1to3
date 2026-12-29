# ==============================================================================
# 🧪 《PythAPCS123》單元 4-3：print() 結尾符號參數 end —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_4_3.py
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
NOTEBOOK_FILE = "PythAPCS123_4-3_print_end_parameter.ipynb"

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


def auto_grade_unit_4_3(env=None):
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
        "太空觀測通知", "校慶運動會", "氣象站氣溫逐日通報",
        "無人商店智慧收銀台", "玩家獲得的經驗值", "密碼分段驗證器",
        "田徑裁判", "捷運語音廣播", "三關金幣累加",
        "公告海報", "自治會公告欄", "資訊安全警報通知卡",
        "三個風速數值", "立體三軸座標", "戰艦雷達掃描",
    )

    def _chk_431_demo(_g):
        exp = "第一行訊息：校長致詞完畢。\n第二行訊息：典禮正式開始！\n第一行訊息：晴空萬里。\n第二行訊息：微風徐徐。\n甲-乙-丙\n丁-戊-己\n"
        if _exact_demo_match(exp, comment_hint="認識結尾參數 end"):
            return True, "已執行 4-3-1 範例：觀察結尾參數 end 與預設換行！"
        return False, "請先點擊 4-3-1 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_431_fill(_g):
        c = _find_work_cell("太空觀測通知", lambda x: {"msg1", "msg2"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到 4-3-1 填空題儲存格，請填入 end='\\n' 並執行！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and len(calls0) == 2 and "end" in calls0[0][1] and calls0[0][1]["end"] == "\n"
                and ns0.get("msg1") == "【觀測快訊】火星衝即將發生！"
                and out0 == "【觀測快訊】火星衝即將發生！\n【觀測建議】請備妥天文望遠鏡。\n"):
            return False, "請確認第一次 print() 明確設定 end='\\n'，依序輸出 msg1 與 msg2！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"msg1": "通知A", "msg2": "通知B"})
        if not (ok1 and len(calls1) == 2 and calls1[0][1].get("end") == "\n" and out1 == "通知A\n通知B\n"):
            return False, "請直接印出變數 msg1 與 msg2，勿寫死文字！"
        return True, "end 參數填寫正確：成功設定 end='\\n' 輸出天文觀測通知！"

    def _chk_431_prac(_g):
        c = _find_work_cell("校慶運動會", lambda x: {"mrnn_evnt", "aftr_evnt"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 mrnn_evnt 與 aftr_evnt 的 4-3-1 練習題儲存格！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(k in ns0 for k in ("mrnn_evnt", "aftr_evnt")) and len(calls0) >= 2):
            return False, "原格執行失敗或缺少變數，請先確認可直接無錯執行！"
        cases = (
            ("上午：100公尺預賽", "下午：大隊接力決賽"),
            ("上午：跳遠與鉛球", "下午：閉幕頒獎典禮"),
            ("上午：開幕", "下午：決賽"),
        )
        for m, a in cases:
            ok, out, _ns, calls = _run_cell(c["tree"], {"mrnn_evnt": m, "aftr_evnt": a})
            if not (ok and len(calls) == 2 and "end" in calls[0][1] and calls[0][1]["end"] == "\n"
                    and out == f"{m}\n{a}\n"):
                return False, "請使用兩次 print()，並在第一次加上 end='\\n' 分行輸出 mrnn_evnt 與 aftr_evnt！"
        return True, "校慶賽程換行公告完成！"

    def _chk_431_chal(_g):
        c = _find_work_cell("氣象站氣溫逐日通報", lambda x: {"temp_today", "temp_tomorrow"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 temp_today 與 temp_tomorrow 的 4-3-1 挑戰題儲存格！"
        def _verify_temp(overrides, t1, t2, forbidden=()):
            ok, out, ns, calls = _run_cell(c["tree"], overrides)
            if not (ok and len(calls) == 2 and "end" in calls[0][1] and calls[0][1]["end"] == "\n"
                    and out.endswith("\n") and not out.endswith("\n\n")):
                return False, None
            lines = out[:-1].split("\n")
            if len(lines) != 2 or any(ln != ln.rstrip() for ln in lines):
                return False, None
            if not (_has_int_token(lines[0], t1) and _has_int_token(lines[1], t2)):
                return False, None
            if t1 != t2 and (_has_int_token(lines[0], t2) or _has_int_token(lines[1], t1)):
                return False, None
            for fb in forbidden:
                if _has_int_token(out, fb):
                    return False, None
            return True, ns
        ok0, ns0 = _verify_temp(None, 28, 31)
        if not (ok0 and _is_int(ns0.get("temp_today")) and _is_int(ns0.get("temp_tomorrow"))
                and ns0["temp_today"] == 28 and ns0["temp_tomorrow"] == 31):
            return False, "請建立純整數 temp_today=28, temp_tomorrow=31，兩次 print() 且第一次加 end='\\n'！"
        ok1, _ = _verify_temp({"temp_today": 19, "temp_tomorrow": 24}, 19, 24, forbidden=(28, 31))
        if not ok1:
            return False, "請直接印出變數 temp_today 與 temp_tomorrow，勿寫死 28 或 31！"
        return True, "氣溫通報設定完成：今天=28度、明天=31度！"

    def _chk_432_demo(_g):
        exp = "載入中...完成！\n本次測驗得分：95\nA79\n"
        if _exact_demo_match(exp, name_hint=("demo_sc043",)):
            return True, "已執行 4-3-2 範例：觀察 end='' 取消換行效果！"
        return False, "請先點擊 4-3-2 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_432_fill(_g):
        c = _find_work_cell("無人商店智慧收銀台", lambda x: "tot_prc043" in x["top_names"])
        if c is None:
            return False, "找不到 4-3-2 填空題儲存格，請填入 end='' 並執行！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and len(calls0) == 2 and calls0[0][1].get("end") == ""
                and _is_int(ns0.get("tot_prc043")) and ns0["tot_prc043"] == 360
                and out0 == "應付總額：360\n"):
            return False, "請在第一次 print() 設定 end=''，接續輸出 tot_prc043！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"tot_prc043": 888})
        if not (ok1 and len(calls1) == 2 and calls1[0][1].get("end") == "" and out1 == "應付總額：888\n"):
            return False, "請印出變數 tot_prc043，勿寫死 360！"
        return True, "取消換行設定正確：end=''！"

    def _chk_432_prac(_g):
        c = _find_work_cell("玩家獲得的經驗值", lambda x: "exp_points" in x["top_names"])
        if c is None:
            return False, "找不到包含 exp_points 的 4-3-2 練習題儲存格！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and "exp_points" in ns0 and len(calls0) >= 2):
            return False, "原格執行失敗或缺少變數，請先確認可直接無錯執行！"
        for ep in (500, 1250, 9999):
            ok, out, _ns, calls = _run_cell(c["tree"], {"exp_points": ep})
            if not (ok and len(calls) == 2 and calls[0][1].get("end") == ""
                    and out == f"獲得經驗值: +{ep}\n"):
                return False, "請使用兩次 print()：先印 '獲得經驗值: +' 並設 end=''，再印 exp_points！"
        return True, "經驗值接續輸出成功！"

    def _chk_432_chal(_g):
        c = _find_work_cell("密碼分段驗證器", lambda x: {"part_a", "part_b", "part_c"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 part_a, part_b, part_c 的 4-3-2 挑戰題儲存格！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and ns0.get("part_a") == "FLAG{" and _is_int(ns0.get("part_b")) and ns0["part_b"] == 2026
                and ns0.get("part_c") == "}"
                and len(calls0) == 3 and calls0[0][1].get("end") == "" and calls0[1][1].get("end") == ""
                and out0 == "FLAG{2026}\n"):
            return False, "請建立 part_a='FLAG{', part_b=2026, part_c='}'，呼叫 3 次 print() 且前 2 次設 end=''！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"part_a": "KEY[", "part_b": 777, "part_c": "]"})
        if not (ok1 and len(calls1) == 3 and calls1[0][1].get("end") == "" and calls1[1][1].get("end") == ""
                and out1 == "KEY[777]\n"):
            return False, "請直接印出變數 part_a, part_b, part_c，勿寫死金鑰！"
        return True, "密碼三片段使用 end='' 拼裝成功！"

    def _chk_433_demo(_g):
        exp = "10 20 30\n第一步: 備料 -> 第二步: 熱鍋 -> 第三步: 出菜！\n蘋果,香蕉,芒果\n"
        if _exact_demo_match(exp, comment_hint="自訂結尾字元 end=' '"):
            return True, "已執行 4-3-3 範例：觀察自訂結尾間隔符號！"
        return False, "請先點擊 4-3-3 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_433_fill(_g):
        c = _find_work_cell("田徑裁判", lambda x: {"winner1", "winner2", "winner3"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到 4-3-3 填空題儲存格，請填入 end=' ' 並執行！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and len(calls0) == 3 and calls0[0][1].get("end") == " " and calls0[1][1].get("end") == " "
                and _is_int(ns0.get("winner1")) and ns0["winner1"] == 15 and out0 == "15 8 23\n"):
            return False, "請在前兩次 print() 設定 end=' '，單行輸出 15 8 23！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"winner1": 4, "winner2": 19, "winner3": 7})
        if not (ok1 and len(calls1) == 3 and calls1[0][1].get("end") == " " and calls1[1][1].get("end") == " "
                and out1 == "4 19 7\n"):
            return False, "請直接印出變數 winner1, winner2, winner3！"
        return True, "結尾空格設定正確：end=' '！"

    def _chk_433_prac(_g):
        c = _find_work_cell("捷運語音廣播", lambda x: {"st1", "st2", "st3"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 st1, st2, st3 的 4-3-3 練習題儲存格！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(k in ns0 for k in ("st1", "st2", "st3")) and len(calls0) >= 2):
            return False, "原格執行失敗或缺少變數，請先確認可直接無錯執行！"
        for a, b, d in (("美濃", "旗山", "高鐵左營"), ("中央公園", "美麗島", "高雄車站"), ("起站", "中站", "終站")):
            ok, out, _ns, calls = _run_cell(c["tree"], {"st1": a, "st2": b, "st3": d})
            if not (ok and len(calls) == 3 and calls[0][1].get("end") == " -> " and calls[1][1].get("end") == " -> "
                    and out == f"{a} -> {b} -> {d}\n"):
                return False, "請使用三次 print()，前兩次設定 end=' -> ' 輸出車站路線！"
        return True, "捷運廣播路線單行箭頭串接完成！"

    def _chk_433_chal(_g):
        c = _find_work_cell("三關金幣累加", lambda x: {"coin1", "coin2", "coin3"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 coin1, coin2, coin3 的 4-3-3 挑戰題儲存格！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        non_nl_ends0 = sum(1 for _a, kw in calls0 if "end" in kw and kw["end"] != "\n")
        if not (ok0 and all(_is_int(ns0.get(k)) for k in ("coin1", "coin2", "coin3"))
                and ns0["coin1"] == 50 and ns0["coin2"] == 80 and ns0["coin3"] == 120
                and len(calls0) >= 3 and non_nl_ends0 >= 2
                and out0 == "50 + 80 + 120 = 250\n"):
            return False, "請建立 coin1=50, coin2=80, coin3=120，至少 3 次 print() 搭配 end 輸出 50 + 80 + 120 = 250！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"coin1": 15, "coin2": 25, "coin3": 60})
        non_nl_ends1 = sum(1 for _a, kw in calls1 if "end" in kw and kw["end"] != "\n")
        if not (ok1 and len(calls1) >= 3 and non_nl_ends1 >= 2 and out1 == "15 + 25 + 60 = 100\n"):
            return False, "請使用 coin1 + coin2 + coin3 動態計算總和，勿寫死 250！"
        return True, "金幣累加算式輸出正確：50 + 80 + 120 = 250！"

    def _chk_434_demo(_g):
        exp = (
            "【旗美高中段考英雄榜】\n\n第一名：王小明同學\n"
            "段落 A：第一小節結束。\n段落 B：緊接著開始。\n"
            "--- 我是對比線 ---\n"
            "段落 C：大章節結束。\n\n段落 D：新章節開展（上方多了一行空白行）。\n"
            "訂單明細確認中...\n====================\n訂單已成立，感謝您的購買！\n"
        )
        if _exact_demo_match(exp, comment_hint="雙重換行與段落分隔"):
            return True, "已執行 4-3-4 範例：觀察 end='\\n\\n' 雙換行排版！"
        return False, "請先點擊 4-3-4 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_434_fill(_g):
        c = _find_work_cell("公告海報", lambda x: {"headline", "content"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到 4-3-4 填空題儲存格，請填入 '\\n\\n' 並執行！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and len(calls0) == 2 and calls0[0][1].get("end") == "\n\n"
                and ns0.get("headline") == "★ 旗美圖書館四月份新書通報 ★"
                and out0 == "★ 旗美圖書館四月份新書通報 ★\n\n本週新增 Python 程式設計與 APCS 演算法專書共 10 冊。\n"):
            return False, "請在第一次 print() 設定 end='\\n\\n' 輸出 headline 與 content！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"headline": "標題X", "content": "內文Y"})
        if not (ok1 and len(calls1) == 2 and calls1[0][1].get("end") == "\n\n" and out1 == "標題X\n\n內文Y\n"):
            return False, "請直接印出變數 headline 與 content！"
        return True, "雙換行排版設定正確：end='\\n\\n'！"

    def _chk_434_prac(_g):
        c = _find_work_cell("自治會公告欄", lambda x: {"notice1", "notice2"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 notice1 與 notice2 的 4-3-4 練習題儲存格！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(k in ns0 for k in ("notice1", "notice2")) and len(calls0) >= 2):
            return False, "原格執行失敗或缺少變數，請先確認可直接無錯執行！"
        cases = (
            ("【公告一】明日全校施打流感疫苗。", "【公告二】下週三舉辦高一英文歌唱比賽。"),
            ("第 1 步：登入校務行政系統。", "第 2 步：填寫選課志願表。"),
            ("訊1", "訊2"),
        )
        for n1, n2 in cases:
            ok, out, _ns, calls = _run_cell(c["tree"], {"notice1": n1, "notice2": n2})
            if not (ok and len(calls) == 2 and calls[0][1].get("end") == "\n\n"
                    and out == f"{n1}\n\n{n2}\n"):
                return False, "請使用兩次 print()，並在第一次設定 end='\\n\\n' 分隔兩則公告！"
        return True, "兩則公告段落分離排版完成！"

    def _chk_434_chal(_g):
        c = _find_work_cell("資訊安全警報通知卡", lambda x: {"alert_title", "alert_action"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 alert_title 與 alert_action 的 4-3-4 挑戰題儲存格！"
        t0 = "【資安重大警告】偵測到異常登入！"
        a0 = "請立即修改您的帳號密碼以確保安全。"
        end_sep = "\n--------------------\n"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and ns0.get("alert_title") == t0 and ns0.get("alert_action") == a0
                and len(calls0) == 2 and calls0[0][1].get("end") == end_sep
                and out0 == f"{t0}{end_sep}{a0}\n"):
            return False, "請建立指定 alert_title/alert_action，並於第一次 print() 設定 end='\\n--------------------\\n'！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"alert_title": "警告A", "alert_action": "動作B"})
        if not (ok1 and len(calls1) == 2 and calls1[0][1].get("end") == end_sep and out1 == f"警告A{end_sep}動作B\n"):
            return False, "請直接印出變數 alert_title 與 alert_action！"
        return True, "資安警報卡分隔線包覆排版完成！"

    def _chk_435_demo(_g):
        exp = "10, 20, 30. (共計 3 筆資料)\n座標點：(5, 12)\nA->B | C->D\n"
        if _exact_demo_match(exp, name_hint=("demo_x043", "demo_y043")):
            return True, "已執行 4-3-5 範例：觀察 sep 與 end 雙參數精密排版！"
        return False, "請先點擊 4-3-5 範例儲存格的 ▶ 播放鍵執行一次！"

    def _chk_435_fill(_g):
        c = _find_work_cell("三個風速數值", lambda x: {"v1", "v2", "v3"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到 4-3-5 填空題儲存格，請填入 sep 與 end 並執行！"
        ok0, out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and len(calls0) == 1 and len(calls0[0][0]) == 3
                and calls0[0][1].get("sep") == "-" and calls0[0][1].get("end") == " km/h\n"
                and _is_int(ns0.get("v1")) and ns0["v1"] == 12 and out0 == "12-15-18 km/h\n"):
            return False, "請設定 sep='-' 與 end=' km/h\\n' 輸出 v1, v2, v3！"
        ok1, out1, _ns1, calls1 = _run_cell(c["tree"], {"v1": 5, "v2": 9, "v3": 21})
        if not (ok1 and len(calls1) == 1 and calls1[0][1].get("sep") == "-" and calls1[0][1].get("end") == " km/h\n"
                and out1 == "5-9-21 km/h\n"):
            return False, "請直接印出變數 v1, v2, v3！"
        return True, "雙參數設定正確：sep='-' 搭配 end=' km/h\\n'！"

    def _chk_435_prac(_g):
        c = _find_work_cell("立體三軸座標", lambda x: {"pos_x", "pos_y", "pos_z"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 pos_x, pos_y, pos_z 的 4-3-5 練習題儲存格！"
        ok0, _out0, ns0, calls0 = _run_cell(c["tree"])
        if not (ok0 and all(k in ns0 for k in ("pos_x", "pos_y", "pos_z")) and len(calls0) >= 2):
            return False, "原格執行失敗或缺少變數，請先確認可直接無錯執行！"
        for x, y, z in ((10, 20, 30), (-5, 0, 15), (7, -3, 42)):
            ok, out, _ns, calls = _run_cell(c["tree"], {"pos_x": x, "pos_y": y, "pos_z": z})
            if not (ok and len(calls) == 2 and calls[0][1].get("end") == ""
                    and len(calls[1][0]) == 3 and calls[1][1].get("sep") == ", " and calls[1][1].get("end") == "]\n"
                    and out == f"Robot Pos: [{x}, {y}, {z}]\n"):
                return False, "請用兩次 print()：先 print('Robot Pos: [', end='')，再 print(pos_x, pos_y, pos_z, sep=', ', end=']\\n')！"
        return True, "機器人三軸座標排版完成！"

    def _chk_435_chal(_g):
        c = _find_work_cell("戰艦雷達掃描", lambda x: {"target1", "target2", "target3"}.issubset(x["top_names"]))
        if c is None:
            return False, "找不到包含 target1, target2, target3 的 4-3-5 挑戰題儲存格！"
        def _verify_radar(overrides, t1, t2, t3):
            ok, out, ns, calls = _run_cell(c["tree"], overrides)
            if not (ok and len(calls) >= 2 and calls[0][1].get("end") == ""
                    and len(calls[1][0]) == 3 and calls[1][1].get("sep") == " m ~ "
                    and " m (掃描完畢)" in str(calls[1][1].get("end", ""))
                    and out == f"[雷達目標掃描]：{t1} m ~ {t2} m ~ {t3} m (掃描完畢)\n"):
                return False, None
            return True, ns
        ok0, ns0 = _verify_radar(None, 150, 320, 480)
        if not (ok0 and all(_is_int(ns0.get(k)) for k in ("target1", "target2", "target3"))
                and ns0["target1"] == 150 and ns0["target2"] == 320 and ns0["target3"] == 480):
            return False, "請建立純整數 target1=150, target2=320, target3=480，並同時使用 sep=' m ~ ' 與 end 輸出！"
        ok1, _ = _verify_radar({"target1": 80, "target2": 210, "target3": 999}, 80, 210, 999)
        if not ok1:
            return False, "請直接印出變數 target1, target2, target3，勿寫死數值！"
        return True, "雷達掃描狀態儀表板輸出成功！"

    test_cases = [
        # 4-3-1 (20 分)
        ("4-3-1", "範例題", "執行範例：認識 end 參數與預設換行", 5, (), _chk_431_demo),
        ("4-3-1", "填空題", "認識 end 參數與預設換行 (end='\\n')", 5, ("msg1", "msg2"), _chk_431_fill),
        ("4-3-1", "練習題", "運動會賽程上午與下午換行輸出", 5, ("mrnn_evnt", "aftr_evnt"), _chk_431_prac),
        ("4-3-1", "挑戰題", "氣象站今明兩天氣溫逐日通報", 5, ("temp_today", "temp_tomorrow"), _chk_431_chal),
        # 4-3-2 (20 分)
        ("4-3-2", "範例題", "執行範例：end='' 取消換行接續輸出", 5, ("demo_sc043",), _chk_432_demo),
        ("4-3-2", "填空題", "取消換行接續輸出金額 (end='')", 5, ("tot_prc043",), _chk_432_fill),
        ("4-3-2", "練習題", "經驗值接續輸出 (exp_points, end='')", 5, ("exp_points",), _chk_432_prac),
        ("4-3-2", "挑戰題", "密碼三片段單行拼裝", 5, ("part_a", "part_b", "part_c"), _chk_432_chal),
        # 4-3-3 (20 分)
        ("4-3-3", "範例題", "執行範例：自訂結尾間隔符號", 5, (), _chk_433_demo),
        ("4-3-3", "填空題", "選手背號單行空格間隔 (end=' ')", 5, ("winner1", "winner2", "winner3"), _chk_433_fill),
        ("4-3-3", "練習題", "捷運語音路線箭頭串聯", 5, ("st1", "st2", "st3"), _chk_433_prac),
        ("4-3-3", "挑戰題", "三關金幣累加算式接續拼裝", 5, ("coin1", "coin2", "coin3"), _chk_433_chal),
        # 4-3-4 (20 分)
        ("4-3-4", "範例題", "執行範例：end='\\n\\n' 雙重換行排版", 5, (), _chk_434_demo),
        ("4-3-4", "填空題", "標題下方雙換行空行排版 (end='\\n\\n')", 5, ("headline", "content"), _chk_434_fill),
        ("4-3-4", "練習題", "兩則重要公告段落拉開", 5, ("notice1", "notice2"), _chk_434_prac),
        ("4-3-4", "挑戰題", "資安警告分隔線包覆排版", 5, ("alert_title", "alert_action"), _chk_434_chal),
        # 4-3-5 (20 分)
        ("4-3-5", "範例題", "執行範例：sep 與 end 雙劍合璧", 5, ("demo_x043", "demo_y043"), _chk_435_demo),
        ("4-3-5", "填空題", "風速連字號與單位結尾雙參數", 5, ("v1", "v2", "v3"), _chk_435_fill),
        ("4-3-5", "練習題", "機器人三軸座標精密排版", 5, ("pos_x", "pos_y", "pos_z"), _chk_435_prac),
        ("4-3-5", "挑戰題", "戰艦雷達目標掃描儀表板", 5, ("target1", "target2", "target3"), _chk_435_chal),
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
        badge = "🏆 滿分榮譽大師（王者金牌 🥇）—— 恭喜完美駕馭 print() 結尾參數 end 與雙劍合璧！"
    elif total_score >= 80:
        badge = "🥈 卓越進階工程師（銀牌徽章 🥈）—— 表現相當亮眼，只差一點點就滿分囉！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 4-3：print() 結尾符號參數 end —— 自動評分報告")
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
        "unit": "4-3",
        "unit_title": "print() 結尾符號參數 end",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_4_3.py",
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
auto_grade_unit_4_3()

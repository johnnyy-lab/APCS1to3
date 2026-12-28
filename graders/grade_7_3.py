# ==============================================================================
# 🧪 《PythAPCS123》單元 7-3：f-string 格式化與排版對齊 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_7_3.py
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
NOTEBOOK_FILE = "PythAPCS123_7-3_fstring_formatting_and_alignment.ipynb"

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


def auto_grade_unit_7_3(env=None):
    import io
    import re
    import copy
    import tokenize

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

    def _strip_comments(src):
        return "\n".join(
            ln for ln in src.splitlines() if not ln.lstrip().startswith("#")
        )

    def _has_comment(cell, marker):
        return marker in _comment_lines(cell["src"])

    ALL_TAGS = (
        "點生命",
        "同學 小華 考了 88 分",
        "自我介紹車票",
        "差是 5",
        "總價是 結果 元",
        "三科成績 chinese、math、english",
        "125.60",
        "num_x / num_y",
        "ntd_amount = 50000",
        "使 9 的左邊留出空白",
        "用 {:4d} 印出變數 num_val",
        "以 {:5d} 印出 1、12 與 123",
        "城市：台南",
        "印出「答案是 」加上 answer 的值",
        "外層用雙引號的 f-string",
    )

    def _is_tagged_other(cell, own_tag):
        cm = _comment_lines(cell["src"])
        for t in ALL_TAGS:
            if t != own_tag and t in cm:
                return True
        return False

    def _find_by_tag_or_fallback(tag, fallback_pred):
        c = _latest_cell(cells, lambda c: _has_comment(c, tag))
        if c is not None:
            return c
        return _latest_cell(cells, lambda c: not _is_tagged_other(c, tag) and fallback_pred(c))

    def _has_node(tree, node_types):
        return any(isinstance(n, node_types) for n in ast.walk(tree))

    def _has_io(tree):
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "input":
                return True
        return False

    def _has_call_name(tree, name):
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == name:
                return True
        return False

    def _fstring_nodes(tree):
        return [n for n in ast.walk(tree) if isinstance(n, ast.JoinedStr)]

    def _fmt_specs(tree):
        specs = []
        for n in ast.walk(tree):
            if isinstance(n, ast.FormattedValue) and n.format_spec is not None:
                specs.append(ast.unparse(n.format_spec))
        return specs

    def _formatted_values(tree):
        return [n for n in ast.walk(tree) if isinstance(n, ast.FormattedValue)]

    def _run_sandbox(tree, stdin_text=""):
        lines_iter = iter(stdin_text.splitlines())

        def _fake_input(prompt=""):
            try:
                return next(lines_iter)
            except StopIteration:
                raise EOFError("EOF when reading a line")

        buf = io.StringIO()
        old_stdout = sys.stdout
        old_stdin = sys.stdin
        ns = {"__name__": "__main__", "input": _fake_input}
        try:
            sys.stdout = buf
            sys.stdin = io.StringIO(stdin_text)
            exec(compile(tree, "<student>", "exec"), ns, ns)
            return True, buf.getvalue(), ns
        except Exception:
            return False, buf.getvalue(), ns
        finally:
            sys.stdout = old_stdout
            sys.stdin = old_stdin

    def _run_with_overrides(tree, overrides):
        t = copy.deepcopy(tree)
        replaced = set()
        new_body = []
        for stmt in t.body:
            if isinstance(stmt, ast.Assign):
                if len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                    nm = stmt.targets[0].id
                    if nm in overrides and nm not in replaced:
                        replaced.add(nm)
                        new_stmt = ast.Assign(
                            targets=[ast.Name(id=nm, ctx=ast.Store())],
                            value=ast.Constant(value=overrides[nm]),
                        )
                        ast.copy_location(new_stmt, stmt)
                        ast.fix_missing_locations(new_stmt)
                        new_body.append(new_stmt)
                        continue
                elif len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Tuple) and isinstance(stmt.value, ast.Tuple):
                    t_elts = stmt.targets[0].elts
                    v_elts = list(stmt.value.elts)
                    if len(t_elts) == len(v_elts):
                        changed = False
                        for i, elt in enumerate(t_elts):
                            if isinstance(elt, ast.Name) and elt.id in overrides and elt.id not in replaced:
                                v_elts[i] = ast.Constant(value=overrides[elt.id])
                                replaced.add(elt.id)
                                changed = True
                        if changed:
                            stmt.value.elts = v_elts
                            ast.fix_missing_locations(stmt)
            new_body.append(stmt)
        # 若學生未先指派變數，補上預設於開頭以支援純運算格
        missing = [
            ast.Assign(
                targets=[ast.Name(id=k, ctx=ast.Store())],
                value=ast.Constant(value=v),
            )
            for k, v in overrides.items()
            if k not in replaced
        ]
        if missing:
            for m in missing:
                ast.fix_missing_locations(m)
            new_body = missing + new_body
        t.body = new_body
        ast.fix_missing_locations(t)
        return _run_sandbox(t)

    def _run_var_or_io(tree, overrides, stdin_text):
        if _has_io(tree):
            return _run_sandbox(tree, stdin_text)
        return _run_with_overrides(tree, overrides)

    def _demo_check(names, value_check, ok_msg, fail_msg):
        if value_check(env):
            return (True, ok_msg)
        c = _latest_cell(cells, lambda c: names <= c["top_names"], include_demo=True)
        if c is not None:
            ok, _, ns = _run_sandbox(c["tree"])
            if ok and value_check(ns):
                return (True, ok_msg)
        return (False, fail_msg)

    def _chk_734_demo(g):
        c = _latest_cell(
            cells,
            lambda c: (not c["top_names"]
                       and bool(_fstring_nodes(c["tree"]))
                       and any("4d" in s for s in _fmt_specs(c["tree"]))),
            include_demo=True,
        )
        if c is None:
            return (False, "請點擊 7-3-4 範例儲存格的『▶ 播放鍵』執行！")
        ok, out, _ = _run_sandbox(c["tree"])
        lines = [ln.rstrip("\r") for ln in out.splitlines() if ln != ""]
        if ok and lines == ["   7", "  42", " 100", "  -7"]:
            return (True, "已成功執行 7-3-4 範例程式！")
        return (False, "請點擊 7-3-4 範例儲存格的『▶ 播放鍵』執行！")

    # --- 填空題 ---
    def _chk_731_fill(g):
        c = _find_by_tag_or_fallback("點生命", lambda c: {"player", "hp073"} <= c["top_names"])
        if c is None or not _fstring_nodes(c["tree"]):
            return (False, "請在 7-3-1 填空題空格填入 {player} 與 {hp073}！")
        for p, h in (("勇者", 80), ("法師", 35)):
            ok, out, _ = _run_with_overrides(c["tree"], {"player": p, "hp073": h})
            if not ok or out.strip() != f"{p} 剩下 {h} 點生命":
                return (False, "請確認輸出為「[player] 剩下 [hp073] 點生命」且使用 f-string！")
        return (True, "f-string 變數插值填寫完全正確！")

    def _chk_732_fill(g):
        c = _find_by_tag_or_fallback("差是 5", lambda c: {"num_1", "num_2"} <= c["top_names"])
        if c is None or not _fstring_nodes(c["tree"]):
            return (False, "請在 7-3-2 填空題大括號內填入 num_1 - num_2！")
        if not any(_has_node(fv.value, ast.Sub) for fv in _formatted_values(c["tree"])):
            return (False, "請直接在大括號內放入減法算式 num_1 - num_2！")
        for a, b in ((12, 7), (20, 3)):
            ok, out, _ = _run_with_overrides(c["tree"], {"num_1": a, "num_2": b})
            if not ok or out.strip() != f"差是 {a - b}":
                return (False, "輸出結果不符，請檢查 num_1 - num_2！")
        return (True, "大括號內嵌入減法運算子 num_1 - num_2 完全正確！")

    def _chk_733_fill(g):
        c = _find_by_tag_or_fallback("125.60", lambda c: "raw_usd073" in c["top_names"])
        if c is None or not _fstring_nodes(c["tree"]) or not any(".2f" in s for s in _fmt_specs(c["tree"])):
            return (False, "請在 7-3-3 填空題冒號後填入 .2f！")
        for v, exp in ((125.6, "125.60"), (7.1, "7.10")):
            ok, out, _ = _run_with_overrides(c["tree"], {"raw_usd073": v})
            if not ok or out.strip() != exp:
                return (False, "輸出結果不符，請確認使用 {:.2f} 固定兩位小數！")
        return (True, "格式化規格 :.2f 填寫完全正確！")

    def _chk_734_fill(g):
        c = _find_by_tag_or_fallback("使 9 的左邊留出空白", lambda c: c["top_names"] == {"seat"})
        if c is None or not _fstring_nodes(c["tree"]) or not any("4d" in s for s in _fmt_specs(c["tree"])):
            return (False, "請在 7-3-4 填空題冒號後填入 4d！")
        for v, exp in ((9, "   9"), (123, " 123")):
            ok, out, _ = _run_with_overrides(c["tree"], {"seat": v})
            lines = [ln.rstrip("\r") for ln in out.splitlines() if ln != ""]
            if not ok or lines != [exp]:
                return (False, "寬度對齊不符：請確認使用 {:4d} 讓左側補齊空白共佔 4 格！")
        return (True, "整數寬度格式化 :4d 填寫完全正確！")

    def _chk_735_fill(g):
        c = _find_by_tag_or_fallback("城市：台南", lambda c: "cty" in c["top_names"])
        if c is None or not _fstring_nodes(c["tree"]):
            return (False, "請在 7-3-5 填空題字串前綴補上 f！")
        for city in ("台南", "高雄"):
            ok, out, _ = _run_with_overrides(c["tree"], {"cty": city})
            if not ok or out.strip() != f"城市：{city}":
                return (False, "輸出不符：請確認引號前有 f 且輸出為「城市：[cty]」！")
        return (True, "成功補齊 f 前綴標記！")

    # --- 練習題 ---
    def _chk_731_prac(g):
        c = _find_by_tag_or_fallback(
            "同學 小華 考了 88 分",
            lambda c: ("name" in c["top_names"] and "score" in c["top_names"])
            or ("考了" in c["unparsed"] and "同學" in c["unparsed"]),
        )
        if c is None or not _fstring_nodes(c["tree"]):
            return (False, "請使用 f-string 輸出「同學 [name] 考了 [score] 分」！")
        cases = [
            ({"name": "小華", "score": 88}, "小華\n88\n", "同學 小華 考了 88 分"),
            ({"name": "阿凱", "score": 100}, "阿凱\n100\n", "同學 阿凱 考了 100 分"),
        ]
        for ov, inp, exp in cases:
            ok, out, _ = _run_var_or_io(c["tree"], ov, inp)
            if not ok or out.strip() != exp:
                return (False, "輸出句子不符：必須為「同學 [name] 考了 [score] 分」（句尾不要加句號）！")
        return (True, "姓名與分數 f-string 句子輸出格式完全正確！")

    def _chk_732_prac(g):
        c = _find_by_tag_or_fallback(
            "總價是 結果 元",
            lambda c: ("unit_price" in c["top_names"] and "quantity" in c["top_names"])
            or "總價是" in c["unparsed"],
        )
        if c is None or not _fstring_nodes(c["tree"]):
            return (False, "請在 f-string 大括號內嵌入 round(unit_price * quantity, 1) 印出總價！")
        if not any(_has_call_name(fv.value, "round") for fv in _formatted_values(c["tree"])):
            return (False, "請直接在大括號內呼叫 round(unit_price * quantity, 1)！")
        cases = [
            ({"unit_price": 12.5, "quantity": 4}, "12.5\n4\n", "總價是 50.0 元"),
            ({"unit_price": 3.25, "quantity": 2}, "3.25\n2\n", "總價是 6.5 元"),
            ({"unit_price": 1.23, "quantity": 3}, "1.23\n3\n", "總價是 3.7 元"),
        ]
        for ov, inp, exp in cases:
            ok, out, _ = _run_var_or_io(c["tree"], ov, inp)
            if not ok or out.strip() != exp:
                return (False, "總價輸出不符，請確認輸出為「總價是 [結果] 元」且留到小數點後一位！")
        return (True, "大括號內乘法計算與 round 四捨五入輸出完全正確！")

    def _chk_733_prac(g):
        c = _find_by_tag_or_fallback(
            "num_x / num_y",
            lambda c: ("num_x" in c["top_names"] and "num_y" in c["top_names"])
            or (any(".2f" in s for s in _fmt_specs(c["tree"]))
                and _has_node(c["tree"], ast.Div)
                and "ntd_amount" not in c["top_names"]
                and "exchange_rate" not in c["top_names"]),
        )
        if c is None or not _fstring_nodes(c["tree"]) or not any(".2f" in s for s in _fmt_specs(c["tree"])):
            return (False, "請使用 {:.2f} 格式印出 num_x / num_y 結果！")
        cases = [
            ({"num_x": 10, "num_y": 3}, "10\n3\n", "3.33"),
            ({"num_x": 7, "num_y": 2}, "7\n2\n", "3.50"),
        ]
        for ov, inp, exp in cases:
            ok, out, _ = _run_var_or_io(c["tree"], ov, inp)
            if not ok or out.strip() != exp:
                return (False, "除法兩位小數輸出不符（例如 7 / 2 需補零印出 3.50）！")
        return (True, "除法計算與 {:.2f} 兩位小數輸出完全正確！")

    def _chk_734_prac(g):
        c = _find_by_tag_or_fallback(
            "用 {:4d} 印出變數 num_val",
            lambda c: "num_val" in c["top_names"],
        )
        if c is None or not _fstring_nodes(c["tree"]) or not any("4d" in s for s in _fmt_specs(c["tree"])):
            return (False, "請使用 f-string 配合 {:4d} 格式印出變數 num_val！")
        cases = [
            ({"num_val": 8}, "8\n", "   8"),
            ({"num_val": 128}, "128\n", " 128"),
        ]
        for ov, inp, exp in cases:
            ok, out, _ = _run_var_or_io(c["tree"], ov, inp)
            lines = [ln.rstrip("\r") for ln in out.splitlines() if ln != ""]
            if not ok or lines != [exp]:
                return (False, "寬度對齊不符：請確認以 {:4d} 印出（例如 8 前面要有 3 個空白）！")
        return (True, "變數 num_val 以 {:4d} 寬度靠右對齊輸出完全正確！")

    def _chk_735_prac(g):
        c = _find_by_tag_or_fallback(
            "印出「答案是 」加上 answer 的值",
            lambda c: "answer" in c["top_names"] or "答案是" in c["unparsed"],
        )
        if c is None or not _fstring_nodes(c["tree"]):
            return (False, "請使用 f-string 印出「答案是 」加上 answer 的值！")
        cases = [
            ({"answer": 42}, "42\n", "答案是 42"),
            ({"answer": 7}, "7\n", "答案是 7"),
        ]
        for ov, inp, exp in cases:
            ok, out, _ = _run_var_or_io(c["tree"], ov, inp)
            if not ok or out.strip() != exp:
                return (False, "輸出不符：請確認輸出為「答案是 [answer]」且引號前有 f！")
        return (True, "答案標籤與變數插值 f-string 輸出完全正確！")

    # --- 挑戰題 ---
    def _chk_731_chal(g):
        c = _find_by_tag_or_fallback(
            "自我介紹車票",
            lambda c: {"class_name", "seat", "nickname"} <= c["top_names"],
        )
        if c is None or not _fstring_nodes(c["tree"]):
            return (False, "請用一個 f-string 印出包含 class_name、seat 與 nickname 的句子！")
        if _has_call_name(c["tree"], "str"):
            return (False, "本題要求不要呼叫 str()，請直接用 f-string 插值喔！")
        for n in ast.walk(c["tree"]):
            if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
                return (False, "本題要求不要使用 + 號拼接，請直接用一個 f-string 插值喔！")
        if not any(len([v for v in js.values if isinstance(v, ast.FormattedValue)]) >= 3 for js in _fstring_nodes(c["tree"])):
            return (False, "請在「單一個 f-string」內同時嵌入班級、座號與暱稱三個變數！")
        for cn, st, nk in (("資一甲", 12, "小虎"), ("資二甲", 5, "阿明")):
            ok, out, _ = _run_with_overrides(c["tree"], {"class_name": cn, "seat": st, "nickname": nk})
            if not ok or cn not in out or str(st) not in out or nk not in out:
                return (False, "輸出需動態包含 class_name、seat 與 nickname 三項的值！")
        return (True, "班級、座號與暱稱單一 f-string 車票印出完全正確！")

    def _chk_732_chal(g):
        c = _find_by_tag_or_fallback(
            "三科成績 chinese、math、english",
            lambda c: {"chinese", "math", "english"} <= c["top_names"],
        )
        if c is None or not _fstring_nodes(c["tree"]):
            return (False, "請在一個 f-string 內印出三科分數及在大括號內以 round(..., 1) 計算平均！")
        fvs = _formatted_values(c["tree"])
        if not any(_has_node(fv.value, ast.Div) and _has_call_name(fv.value, "round") for fv in fvs):
            return (False, "請直接在大括號內寫出包含 / 與 round(..., 1) 的平均算式！")
        cases = [
            ({"chinese": 80, "math": 90, "english": 85}, ["80", "90", "85", "85.0"]),
            ({"chinese": 70, "math": 80, "english": 76}, ["70", "80", "76", "75.3"]),
        ]
        for ov, tokens in cases:
            ok, out, _ = _run_with_overrides(c["tree"], ov)
            if not ok or any(tok not in out for tok in tokens):
                return (False, "輸出需動態包含三科分數與四捨五入至小數一位的平均值！")
        return (True, "三科成績與平均運算式嵌入完全正確！")

    def _chk_733_chal(g):
        c = _find_by_tag_or_fallback(
            "ntd_amount = 50000",
            lambda c: {"ntd_amount", "exchange_rate"} <= c["top_names"],
        )
        if c is None or not _fstring_nodes(c["tree"]) or not any(".2f" in s for s in _fmt_specs(c["tree"])):
            return (False, "請以單斜線除法換算美金，並以 {:.2f} 印出包含兩位小數的美金金額！")
        if not _has_node(c["tree"], ast.Div):
            return (False, "本題需要使用單斜線除法 / 換算美金喔！")
        cases = [
            ({"ntd_amount": 50000, "exchange_rate": 31.85}, r"(?<!\d)1569\.86(?!\d)"),
            ({"ntd_amount": 1000, "exchange_rate": 32.0}, r"(?<!\d)31\.25(?!\d)"),
        ]
        for ov, pat in cases:
            ok, out, _ = _run_with_overrides(c["tree"], ov)
            if not ok or not re.search(pat, out):
                return (False, "美金換算結果不符，請確認 ntd_amount / exchange_rate 並以 {:.2f} 輸出！")
        return (True, "匯率換算除法與 {:.2f} 美金格式輸出完全正確！")

    def _chk_734_chal(g):
        c = _find_by_tag_or_fallback(
            "以 {:5d} 印出 1、12 與 123",
            lambda c: any("5d" in s for s in _fmt_specs(c["tree"])),
        )
        if c is None:
            return (False, "請分別用三行 print 以 {:5d} 印出 1、12 與 123！")
        if _has_node(c["tree"], ast.List):
            return (False, "本題提示還不要使用串列喔，請分別用三行 print！")
        print_cnt = sum(
            1 for n in ast.walk(c["tree"])
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "print"
        )
        spec_5d_cnt = sum(1 for s in _fmt_specs(c["tree"]) if "5d" in s)
        if print_cnt < 3 or spec_5d_cnt < 3:
            return (False, "請分別使用三行 print 與三個 {:5d} 格式化輸出！")
        ok, out, _ = _run_sandbox(c["tree"])
        lines = [ln.rstrip("\r") for ln in out.splitlines() if ln != ""]
        if not ok or lines != ["    1", "   12", "  123"]:
            return (False, "對齊輸出不符：三行必須分別為 '    1'、'   12'、'  123'（寬度 5 靠右對齊）！")
        return (True, "三行整數 {:5d} 對齊排版完全正確！")

    def _has_double_quoted_fstring(src):
        fstr_start = getattr(tokenize, "FSTRING_START", -1)
        try:
            for tok in tokenize.generate_tokens(io.StringIO(src).readline):
                if tok.type == fstr_start and tok.string.endswith('"'):
                    return True
        except tokenize.TokenError:
            return False
        return False

    def _chk_735_chal(g):
        c = _find_by_tag_or_fallback(
            "外層用雙引號的 f-string",
            lambda c: {"speaker", "message"} <= c["top_names"],
        )
        if c is None or not _fstring_nodes(c["tree"]):
            return (False, "請在外層雙引號 f-string 中，以單引號包裹 {message} 並正確印出！")
        if not _has_double_quoted_fstring(c["src"]):
            return (False, "本題要求外層使用雙引號的 f-string（f\"...\"）喔！")
        for sp, msg in (("老師", "記得存檔"), ("學長", "早點睡")):
            ok, out, _ = _run_with_overrides(c["tree"], {"speaker": sp, "message": msg})
            if not ok or sp not in out or f"'{msg}'" not in out or "{message}" in out:
                return (False, "輸出不符：請確認同時包含 speaker 並用單引號包住 message 的值，且沒有原樣印出 {message}！")
        return (True, "雙引號外層嵌入單引號變數 message 完全正確！")

    test_cases = [
        # ----------------------------------------------------------------------
        # 7-3-1 f-string 核心語法與大括號插值 (20 分)
        # ----------------------------------------------------------------------
        ("7-3-1", "範例題", "f-string 變數插值範例 (demo_nm, demo_sc073, demo_ntc)", 5, ("demo_nm", "demo_sc073", "demo_ntc"),
         lambda g: _demo_check(
             {"demo_nm", "demo_sc073", "demo_ntc"},
             lambda ns: (ns.get("demo_nm") == "小明"
                         and ns.get("demo_sc073") == 90
                         and ns.get("demo_ntc") == "同學 小明 的分數是 90 分。"),
             "已成功執行 7-3-1 範例程式！",
             "請點擊 7-3-1 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-3-1", "填空題", "變數插值填空 (f\"{player} 剩下 {hp073} 點生命\")", 5, ("player", "hp073"), _chk_731_fill),

        ("7-3-1", "練習題", "同學成績單句子格式化 (同學 小華 考了 88 分)", 5, (), _chk_731_prac),

        ("7-3-1", "挑戰題", "自我介紹車票排版 (class_name, seat, nickname)", 5, (), _chk_731_chal),

        # ----------------------------------------------------------------------
        # 7-3-2 大括號內直接嵌入表達式運算 (20 分)
        # ----------------------------------------------------------------------
        ("7-3-2", "範例題", "大括號嵌入算式範例 (demo_a073, demo_b073, demo_p073, demo_c073)", 5, ("demo_a073", "demo_b073", "demo_p073", "demo_c073"),
         lambda g: _demo_check(
             {"demo_a073", "demo_b073", "demo_p073", "demo_c073"},
             lambda ns: (ns.get("demo_a073") == 8 and ns.get("demo_b073") == 5
                         and ns.get("demo_p073") == 19.9 and ns.get("demo_c073") == 3),
             "已成功執行 7-3-2 範例程式！",
             "請點擊 7-3-2 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-3-2", "填空題", "大括號嵌入相減算式 (f\"差是 {num_1 - num_2}\")", 5, ("num_1", "num_2"), _chk_732_fill),

        ("7-3-2", "練習題", "計算總價並以 round 留一位 (總價是 結果 元)", 5, (), _chk_732_prac),

        ("7-3-2", "挑戰題", "三科分數與平均嵌入算式", 5, (), _chk_732_chal),

        # ----------------------------------------------------------------------
        # 7-3-3 浮點數精度控制：{:.2f} 格式化 (20 分)
        # ----------------------------------------------------------------------
        ("7-3-3", "範例題", "小數固定位數範例 (demo_no, demo_v073)", 5, ("demo_no", "demo_v073"),
         lambda g: _demo_check(
             {"demo_no", "demo_v073"},
             lambda ns: ns.get("demo_no") == 7.5 and ns.get("demo_v073") == 3.1415926,
             "已成功執行 7-3-3 範例程式！",
             "請點擊 7-3-3 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-3-3", "填空題", "浮點數固定兩位小數格式 (:.2f)", 5, ("raw_usd073",), _chk_733_fill),

        ("7-3-3", "練習題", "除法精確兩位小數 (num_x / num_y: {:.2f})", 5, (), _chk_733_prac),

        ("7-3-3", "挑戰題", "台幣換美金匯率換算精確兩位小數", 5, ("ntd_amount", "exchange_rate"), _chk_733_chal),

        # ----------------------------------------------------------------------
        # 7-3-4 整數寬度與靠右對齊：{:4d} (20 分)
        # ----------------------------------------------------------------------
        ("7-3-4", "範例題", "整數預留固定寬度範例 ({:4d})", 5, (), _chk_734_demo),

        ("7-3-4", "填空題", "整數寬度 4 格格式化 (:4d)", 5, ("seat",), _chk_734_fill),

        ("7-3-4", "練習題", "變數 num_val 之 {:4d} 排版輸出", 5, (), _chk_734_prac),

        ("7-3-4", "挑戰題", "三行數字 {:5d} 個位數直排對齊", 5, (), _chk_734_chal),

        # ----------------------------------------------------------------------
        # 7-3-5 f-string 常見陷阱與引號使用 (20 分)
        # ----------------------------------------------------------------------
        ("7-3-5", "範例題", "漏寫 f 與引號避撞範例 (demo_sc14)", 5, ("demo_sc14",),
         lambda g: _demo_check(
             {"demo_sc14"},
             lambda ns: ns.get("demo_sc14") == 80,
             "已成功執行 7-3-5 範例程式！",
             "請點擊 7-3-5 範例儲存格的『▶ 播放鍵』執行！"
         )),

        ("7-3-5", "填空題", "引號前方補齊 f 標記 (f\"城市：{cty}\")", 5, ("cty",), _chk_735_fill),

        ("7-3-5", "練習題", "輸出「答案是 [answer]」f-string", 5, (), _chk_735_prac),

        ("7-3-5", "挑戰題", "外雙內單引號 message 包裹插值", 5, (), _chk_735_chal),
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
        badge = '🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 f-string 語法、運算式嵌入、{:.2f} 精度與 {:4d} 對齊排版，字串格式化宗師！'
    elif total_score >= 80:
        badge = '🥈 卓越冒險者（銀牌徽章 🥈）—— 表現優異，f-string 大括號運算與格式化參數運用純熟！'
    elif total_score >= 60:
        badge = '🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目微調 f 前綴與對齊規格！'
    else:
        badge = '🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 7-3：f-string 格式化與排版對齊 —— 自動評分報告")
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
        "unit": "7-3",
        "unit_title": "f-string 格式化與排版對齊",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_7_3.py",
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
auto_grade_unit_7_3()

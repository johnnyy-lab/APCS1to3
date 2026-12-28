# ==============================================================================
# 🧪 《PythAPCS123》單元 10-5：字典在 APCS 的經典解題模式 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_10_5.py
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
NOTEBOOK_FILE = "PythAPCS123_10-5_dictionary_apcs_patterns.ipynb"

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


def auto_grade_unit_10_5(env=None):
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
        final_google_name = "未認證"
        combined_display_name = f"{declared_name} (未認證)"

    # 4. 取得台灣時間（UTC+8）
    tz_tw = timezone(timedelta(hours=8))
    timestamp_str = datetime.now(tz_tw).strftime("%Y-%m-%d %H:%M:%S")

    # --------------------------------------------------------------------------
    # 單元 10-5 專用工具：逐格 AST 定位＋固定變數覆寫沙盒對拍
    # --------------------------------------------------------------------------
    import io
    import re
    import copy
    import contextlib

    cells = _parsed_cells(env)

    def _first_line(cell):
        lines = cell["src"].strip().splitlines()
        return lines[0] if lines else ""

    def _match_tag(cell, keyword):
        return keyword in _first_line(cell)

    def _is_tagged(cell):
        head = _first_line(cell)
        return any(k in head for k in ("10.5.1", "10.5.2", "10.5.3", "10.5.4", "10.5.5", "10.5.6"))

    def _find_cell(tag, fallback_pred):
        found = _latest_cell(cells, lambda c: _match_tag(c, tag))
        if found is not None:
            return found
        return _latest_cell(cells, lambda c: not _is_tagged(c) and fallback_pred(c))

    def _has_call(cell, func_name):
        for node in ast.walk(cell["tree"]):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id == func_name:
                    return True
                if isinstance(node.func, ast.Attribute) and node.func.attr == func_name:
                    return True
        return False

    def _has_node(cell, node_type):
        return any(isinstance(node, node_type) for node in ast.walk(cell["tree"]))

    def _has_dict_usage(cell):
        return _has_node(cell, ast.Dict) or _has_node(cell, ast.DictComp) or _has_call(cell, "dict") or _has_call(cell, "fromkeys")

    def _has_nested_for(cell):
        for node in ast.walk(cell["tree"]):
            if isinstance(node, ast.For):
                for inner in ast.walk(ast.Module(body=node.body, type_ignores=[])):
                    if isinstance(inner, ast.For):
                        return True
        return False

    def _collect_assign_names(target):
        names = set()
        if isinstance(target, ast.Name):
            names.add(target.id)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for elt in target.elts:
                names.update(_collect_assign_names(elt))
        return names

    def _run_with_overrides(cell, overrides):
        tree_copy = copy.deepcopy(cell["tree"])
        last_pos = {}
        for idx, stmt in enumerate(tree_copy.body):
            if isinstance(stmt, ast.Assign):
                for t in stmt.targets:
                    for nm in _collect_assign_names(t):
                        if nm in overrides:
                            last_pos[nm] = idx
            elif isinstance(stmt, ast.AnnAssign):
                for nm in _collect_assign_names(stmt.target):
                    if nm in overrides:
                        last_pos[nm] = idx
        insertions = []
        for nm, lit in overrides.items():
            assign_stmt = ast.parse(f"{nm} = {lit!r}").body[0]
            pos = last_pos[nm] + 1 if nm in last_pos else 0
            insertions.append((pos, assign_stmt))
        insertions.sort(key=lambda pair: pair[0], reverse=True)
        for pos, stmt in insertions:
            tree_copy.body.insert(pos, stmt)
        ast.fix_missing_locations(tree_copy)
        buf = io.StringIO()
        ns = {}
        try:
            with contextlib.redirect_stdout(buf):
                exec(compile(tree_copy, "<student>", "exec"), ns, ns)
        except Exception as exc:
            return None, None, f"{type(exc).__name__}: {exc}"
        return buf.getvalue().replace("\r\n", "\n"), ns, None

    def _non_empty_lines(text):
        return [ln.strip() for ln in text.splitlines() if ln.strip()]

    def _extract_ints(text):
        return [int(tok) for tok in re.findall(r"-?\d+", text)]

    def _extract_literal_from_line(ln, expected_type):
        try:
            parsed_obj = ast.literal_eval(ln)
            if type(parsed_obj) is expected_type:
                return parsed_obj
        except Exception:
            pass
        pairs = {list: ("[", "]"), dict: ("{", "}"), tuple: ("(", ")")}
        if expected_type in pairs:
            left_ch, right_ch = pairs[expected_type]
            if left_ch in ln and right_ch in ln:
                start_idx = ln.find(left_ch)
                end_idx = ln.rfind(right_ch)
                if start_idx < end_idx:
                    try:
                        parsed_obj = ast.literal_eval(ln[start_idx : end_idx + 1])
                        if type(parsed_obj) is expected_type:
                            return parsed_obj
                    except Exception:
                        pass
        return None

    # --------------------------------------------------------------------------
    # 範例題（6 題共 25 分）
    # --------------------------------------------------------------------------
    def _chk_ex1(g):
        if g.get("demo_wcnts") == {"apple": 3, "banana": 2, "orange": 1} and g.get("demo_ncnts") == {1000000000: 3, -999999: 2, 5: 1}:
            return True, "已執行範例 10.5.1（動態頻率統計）！"
        return False, "請執行上方『10.5.1 範例』儲存格。"

    def _chk_ex2(g):
        if g.get("demo_tot_v") == 16:
            return True, "已執行範例 10.5.2（羅馬數字查表法）！"
        return False, "請執行上方『10.5.2 範例』儲存格。"

    def _chk_ex3(g):
        if g.get("demo_rmap") == {70: 0, 88: 1, 95: 2, 100: 3} and g.get("demo_cmpsc") == [1, 2, 0, 1, 3, 0]:
            return True, "已執行範例 10.5.3（相對排名離散化）！"
        return False, "請執行上方『10.5.3 範例』儲存格。"

    def _chk_ex4(g):
        if g.get("demo_nm_id") == {"Alice": "E101", "Bob": "E102", "Charlie": "E103"}:
            return True, "已執行範例 10.5.4（雙向極速查詢）！"
        return False, "請執行上方『10.5.4 範例』儲存格。"

    def _chk_ex5(g):
        if g.get("demo_gbckt") == {7: ["Alice", "Charlie"], 8: ["Bob", "Eva"], 9: ["David"]}:
            return True, "已執行範例 10.5.5（依年級收集分組）！"
        return False, "請執行上方『10.5.5 範例』儲存格。"

    def _chk_ex6(g):
        if g.get("demo_lstps") == 10000 and g.get("demo_dstps") == 1:
            return True, "已執行範例 10.5.6（比對步數與效能差異）！"
        return False, "請執行上方『10.5.6 範例』儲存格。"

    # --------------------------------------------------------------------------
    # 填空題（6 題共 25 分）
    # --------------------------------------------------------------------------
    def _chk_fill1(g):
        if g.get("tally") != {"Alice": 3, "Bob": 2, "Charlie": 1}:
            return False, "請補齊 tally.get(candidate, 0) + 1。"
        cell = _find_cell("10.5.1 填空", lambda c: "tally" in c["unparsed"] and "votes" in c["unparsed"])
        if cell is not None and not _has_call(cell, "get"):
            return False, "請使用 tally.get(candidate, 0) + 1 累計票數。"
        return True, "投票計數 get() 填空正確！"

    def _chk_fill2(g):
        if g.get("month_num") != 5:
            return False, "請補齊 month_map.get(tg_mnth, -1)。"
        cell = _find_cell("10.5.2 填空", lambda c: "month_map" in c["unparsed"] and "tg_mnth" in c["unparsed"])
        if cell is not None and not _has_call(cell, "get"):
            return False, "請使用 month_map.get(tg_mnth, -1) 查表。"
        return True, "月份縮寫轉數字查表填空正確！"

    def _chk_fill3(g):
        if g.get("crd_rnk") != {105: 0, 500: 1, 1000: 2, 99999: 3}:
            return False, "請補齊 crd_rnk[pos] = rank。"
        return True, "座標壓縮表填空正確！"

    def _chk_fill4(g):
        if g.get("mrs_dcd") != {".-": "A", "-...": "B", "-.-.": "C"}:
            return False, "請補齊 mrs_dcd[code] = letter。"
        cell = _find_cell("10.5.4 填空", lambda c: "mrs_encd" in c["unparsed"] and "mrs_dcd" in c["unparsed"])
        if cell is not None and not _has_call(cell, "items"):
            return False, "請使用 mrs_encd.items() 走訪鍵值對。"
        return True, "摩斯解碼反向字典填空正確！"

    def _chk_fill5(g):
        if g.get("prty_grps") != {"EVEN": [12, 24, 30], "ODD": [7, 19, 15]}:
            return False, "請在兩個 append(___) 中填入 num。"
        return True, "奇偶數分組收集填空正確！"

    def _chk_fill6(g):
        if g.get("is_valid") is not True:
            return False, "請在 is_valid = query_user ___ whtl_dct 中填入 in。"
        cell = _find_cell("10.5.6 填空", lambda c: "whtl_dct" in c["unparsed"] and "query_user" in c["unparsed"])
        if cell is not None and not _has_node(cell, ast.In):
            return False, "請使用 in 運算子檢查 query_user 是否在 whtl_dct 中。"
        return True, "白名單 O(1) 查詢填空正確！"

    # --------------------------------------------------------------------------
    # 練習題（6 題共 25 分，全部固定變數覆寫沙盒對拍）
    # --------------------------------------------------------------------------
    def _chk_prac1(g):
        cell = _find_cell("10.5.1 練習", lambda c: "ballot_box" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.5.1 練習題：最高票選拔統計機』。"
        cases = [
            ({"ballot_box": ["A", "B", "A", "C", "B", "A"]}, ("A", 3)),
            ({"ballot_box": ["cat", "dog", "cat", "dog", "dog"]}, ("dog", 3)),
            ({"ballot_box": ["X", "Y", "X", "Y"]}, ("X", 2)),
        ]
        for ov, (exp_name, exp_cnt) in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not lines or exp_name not in lines[-1] or _extract_ints(lines[-1]) != [exp_cnt]:
                return False, f"最高票輸出不符，預期：{exp_name}（{exp_cnt} 票）。"
        return True, "最高票選拔統計機通過！"

    def _chk_prac2(g):
        cell = _find_cell("10.5.2 練習", lambda c: "exch_rts" in c["unparsed"] and "trns" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.5.2 練習題：外幣匯率試算器』。"
        cases = [
            ({"exch_rts": {"USD": 31, "JPY": 0.21, "EUR": 34}, "trns": [("USD", 100), ("JPY", 10000), ("EUR", 50)]}, 6900),
            ({"exch_rts": {"USD": 30, "KRW": 0.025}, "trns": [("USD", 10), ("KRW", 20000)]}, 800),
        ]
        for ov, exp_twd in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != [exp_twd]:
                return False, f"折合新台幣總額不符，預期：{exp_twd}。"
        return True, "外幣匯率試算器通過！"

    def _chk_prac3(g):
        cell = _find_cell("10.5.3 練習", lambda c: "runner_ids" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.5.3 練習題：選手背號稠密排名轉換器』。"
        cases = [
            ({"runner_ids": [805, 102, 550, 102, 805]}, [2, 0, 1, 0, 2]),
            ({"runner_ids": [99, 10, 50]}, [2, 0, 1]),
        ]
        for ov, exp_lst in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            matched = any(_extract_literal_from_line(ln, list) == exp_lst for ln in lines)
            if not matched:
                return False, f"壓縮結果不符，預期：{exp_lst!r}。"
        return True, "選手背號稠密排名轉換器通過！"

    def _chk_prac4(g):
        cell = _find_cell("10.5.4 練習", lambda c: "agnt_cds" in c["unparsed"] and "queries" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.5.4 練習題：情報員暗號雙向翻譯機』。"
        cases = [
            ({"agnt_cds": {"Bond": "007", "Hunt": "IMF01", "Bourne": "T100"}, "queries": [("CODE", "Bond"), ("NAME", "IMF01")]}, ["007", "Hunt"]),
            ({"agnt_cds": {"Neo": "ONE", "Trinity": "TWO"}, "queries": [("NAME", "ONE"), ("CODE", "Trinity")]}, ["Neo", "TWO"]),
        ]
        for ov, exp_lines in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if lines != exp_lines:
                return False, f"查詢輸出不符，預期：{' / '.join(exp_lines)}。"
        return True, "情報員暗號雙向翻譯機通過！"

    def _chk_prac5(g):
        cell = _find_cell("10.5.5 練習", lambda c: "wrds105" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.5.5 練習題：單字首字母分組歸檔器』。"
        cases = [
            ({"wrds105": ["apple", "ant", "banana", "bear", "cat"]}, [("A", ["apple", "ant"]), ("B", ["banana", "bear"]), ("C", ["cat"])]),
            ({"wrds105": ["dog", "duck", "elephant"]}, [("D", ["dog", "duck"]), ("E", ["elephant"])]),
        ]
        for ov, exp_rows in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) != len(exp_rows):
                return False, f"輸出行數不符，預期 {len(exp_rows)} 行。"
            for ln, (ch, group_lst) in zip(lines, exp_rows):
                if not ln.startswith(ch) or _extract_literal_from_line(ln, list) != group_lst:
                    return False, f"分組不符，預期：{ch} : {group_lst!r}。"
        return True, "單字首字母分組歸檔器通過！"

    def _chk_prac6(g):
        cell = _find_cell("10.5.6 練習", lambda c: "raw_stream" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.5.6 練習題：極速資料去重過濾』。"
        if _has_call(cell, "count"):
            return False, "本題禁止使用 list.count()，請改用字典以 O(1) 判定重複！"
        if not _has_dict_usage(cell):
            return False, "請使用字典（如 seen_dict）記錄已出現的元素。"
        cases = [
            ({"raw_stream": [4, 2, 4, 3, 2, 5, 1, 3]}, [4, 2, 3, 5, 1]),
            ({"raw_stream": ["apple", "banana", "apple", "orange"]}, ["apple", "banana", "orange"]),
        ]
        for ov, exp_lst in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not any(_extract_literal_from_line(ln, list) == exp_lst for ln in lines):
                return False, f"去重結果不符，預期：{exp_lst!r}。"
        return True, "極速 O(N) 去重過濾通過！"

    # --------------------------------------------------------------------------
    # 挑戰題（6 題共 25 分，全部固定變數覆寫沙盒對拍）
    # --------------------------------------------------------------------------
    def _chk_chal1(g):
        cell = _find_cell("10.5.1 挑戰", lambda c: "ns9" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.5.1 挑戰題：尋找唯一落單的幸運號碼』。"
        if not _has_dict_usage(cell):
            return False, "請使用字典頻率統計找出只出現 1 次的號碼。"
        cases = [
            ({"ns9": [7, 3, 5, 3, 7, 9, 5]}, 9),
            ({"ns9": [2, 2, 4, 8, 8, 2]}, 4),
        ]
        for ov, exp in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != [exp]:
                return False, f"落單幸運號碼不符，預期：{exp}。"
        return True, "唯一落單幸運號碼挑戰通過！"

    def _chk_chal2(g):
        cell = _find_cell("10.5.2 挑戰", lambda c: "wkdy_map" in c["unparsed"] and "day1" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.5.2 挑戰題：英文星期天數差計算』。"
        cases = [
            ({"day1": "Fri", "day2": "Mon"}, 3),
            ({"day1": "Mon", "day2": "Fri"}, 4),
            ({"day1": "Wed", "day2": "Wed"}, 0),
        ]
        for ov, exp in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != [exp]:
                return False, f"當 {ov['day1']} -> {ov['day2']} 時預期經過 {exp} 天。"
        return True, "英文星期天數差計算通過！"

    def _chk_chal3(g):
        cell = _find_cell("10.5.3 挑戰", lambda c: "compressed" in c["unparsed"] and "rnk_val" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.5.3 挑戰題：離散化反向解碼器』。"
        cases = [
            ({"compressed": [1, 0, 2, 0], "rnk_val": {0: 1000, 1: 5000, 2: 9999}}, [5000, 1000, 9999, 1000]),
            ({"compressed": [1, 0, 1], "rnk_val": {0: 100, 1: 200}}, [200, 100, 200]),
        ]
        for ov, exp_lst in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not any(_extract_literal_from_line(ln, list) == exp_lst for ln in lines):
                return False, f"還原數列不符，預期：{exp_lst!r}。"
        return True, "離散化反向解碼器通過！"

    def _chk_chal4(g):
        cell = _find_cell("10.5.4 挑戰", lambda c: "score_dict" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.5.4 挑戰題：一對多反向分組索引』。"
        cases = [
            ({"score_dict": {"Alice": 90, "Bob": 80, "Charlie": 90, "David": 70, "Eva": 80}}, {90: ["Alice", "Charlie"], 80: ["Bob", "Eva"], 70: ["David"]}),
            ({"score_dict": {"A": 100, "B": 60, "C": 100}}, {100: ["A", "C"], 60: ["B"]}),
        ]
        for ov, exp_dct in cases:
            out, ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            matched = ns.get("sc_nms") == exp_dct or any(_extract_literal_from_line(ln, dict) == exp_dct for ln in _non_empty_lines(out))
            if not matched:
                return False, f"反向索引字典不符，預期：{exp_dct!r}。"
        return True, "一對多反向分組索引通過！"

    def _chk_chal5(g):
        cell = _find_cell("10.5.5 挑戰", lambda c: "num_lst105" in c["unparsed"] and "k105" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.5.5 挑戰題：餘數分桶總和統計』。"
        cases = [
            ({"num_lst105": [10, 14, 21, 25, 33, 42, 50], "k105": 3}, [96, 35, 64]),
            ({"num_lst105": [2, 4, 5, 7, 12], "k105": 2}, [18, 12]),
        ]
        for ov, exp_sums in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            ints_found = set(_extract_ints(out))
            if not all(s in ints_found for s in exp_sums):
                return False, f"輸出未包含全部預期餘數分組總和：{exp_sums}。"
        return True, "餘數分桶總和統計通過！"

    def _chk_chal6(g):
        cell = _find_cell("10.5.6 挑戰", lambda c: "list_a" in c["unparsed"] and "list_b" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.5.6 挑戰題：兩數串列交集元素極速提取』。"
        if _has_nested_for(cell):
            return False, "本題禁止使用雙層巢狀 for 迴圈，請改用字典雜湊查詢！"
        if not _has_dict_usage(cell):
            return False, "請先將 list_a 存入字典再走訪 list_b。"
        cases = [
            ({"list_a": [1, 3, 5, 7, 9], "list_b": [2, 3, 6, 7, 10]}, [3, 7]),
            ({"list_a": [10, 20, 30, 40], "list_b": [20, 40, 60]}, [20, 40]),
        ]
        for ov, exp_lst in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not any(_extract_literal_from_line(ln, list) == exp_lst for ln in lines):
                return False, f"共同交集元素不符，預期：{exp_lst!r}。"
        return True, "O(N + M) 字典交集提取挑戰通過！"

    test_cases = [
        ("10-5-1", "範例題", "單字與大數值動態頻率統計", 5, ["demo_wcnts", "demo_ncnts"], _chk_ex1),
        ("10-5-1", "填空題", "以 get() 補齊投票開票計數", 5, ["tally"], _chk_fill1),
        ("10-5-1", "練習題", "最高票選拔統計機", 5, [], _chk_prac1),
        ("10-5-1", "挑戰題", "尋找唯一落單的幸運號碼", 5, [], _chk_chal1),

        ("10-5-2", "範例題", "羅馬數字字串求和查表法", 4, ["demo_tot_v"], _chk_ex2),
        ("10-5-2", "填空題", "月份縮寫轉數字查表", 4, ["month_num"], _chk_fill2),
        ("10-5-2", "練習題", "外幣匯率試算器", 4, [], _chk_prac2),
        ("10-5-2", "挑戰題", "英文星期天數差計算", 4, [], _chk_chal2),

        ("10-5-3", "範例題", "學生成績相對排名離散化", 4, ["demo_rmap", "demo_cmpsc"], _chk_ex3),
        ("10-5-3", "填空題", "建立座標壓縮字典", 4, ["crd_rnk"], _chk_fill3),
        ("10-5-3", "練習題", "選手背號稠密排名轉換器", 4, [], _chk_prac3),
        ("10-5-3", "挑戰題", "離散化反向解碼器", 4, [], _chk_chal3),

        ("10-5-4", "範例題", "工號與姓名雙向極速查詢", 4, ["demo_nm_id"], _chk_ex4),
        ("10-5-4", "填空題", "反向字典建置", 4, ["mrs_dcd"], _chk_fill4),
        ("10-5-4", "練習題", "情報員暗號雙向翻譯機", 4, [], _chk_prac4),
        ("10-5-4", "挑戰題", "一對多反向分組索引", 4, [], _chk_chal4),

        ("10-5-5", "範例題", "依年級收集學生名單", 4, ["demo_gbckt"], _chk_ex5),
        ("10-5-5", "填空題", "奇偶數分組收集", 4, ["prty_grps"], _chk_fill5),
        ("10-5-5", "練習題", "單字首字母分組歸檔器", 4, [], _chk_prac5),
        ("10-5-5", "挑戰題", "餘數分桶總和統計", 4, [], _chk_chal5),

        ("10-5-6", "範例題", "比對步數模擬與效能差異", 4, ["demo_lstps", "demo_dstps"], _chk_ex6),
        ("10-5-6", "填空題", "建立極速過濾白名單", 4, ["is_valid"], _chk_fill6),
        ("10-5-6", "練習題", "極速資料去重過濾（O(N)）", 4, [], _chk_prac6),
        ("10-5-6", "挑戰題", "兩串列交集極速提取（O(N+M)）", 4, [], _chk_chal6),
    ]

    item_results = []
    pass_count = 0
    item_outputs = []

    for uid, qtype, name, pts, watch, checker in test_cases:
        try:
            ok, msg = checker(env)
        except Exception as exc:
            ok, msg = False, f"檢驗時發生異常：{exc}"

        item_score = pts if ok else 0
        if ok:
            total_score += pts
            pass_count += 1
            icon = "✅"
            status = f"通過 (+{pts}分)"
        else:
            icon = "❌"
            status = "未通過 (0分)"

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
        badge = '🏆 完美滿分！你已經徹底攻克字典與 APCS 解題模式核心技術，具備 APCS 實戰高手水準！'
    elif total_score >= 80:
        badge = '🌟 優秀！觀念掌握非常扎實，稍微細心檢查即可登峰造極！'
    elif total_score >= 60:
        badge = '👍 及格！基本概念已建立，建議複習未通過的題目加強熟悉度！'
    else:
        badge = '💪 請再接再厲！建議回到上方微型階梯逐題操作並執行程式碼！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 10-5：字典在 APCS 的經典解題模式 —— 自動評分報告")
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

    log_data = {
        "unit": "10-5",
        "unit_title": "字典在 APCS 的經典解題模式",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_10_5.py",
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
auto_grade_unit_10_5()

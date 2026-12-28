# ==============================================================================
# 🧪 《PythAPCS123》單元 10-7：集合代數運算子與范氏圖解題實戰 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_10_7.py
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
NOTEBOOK_FILE = "PythAPCS123_10-7_set_operations_and_venn_diagram.ipynb"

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


def auto_grade_unit_10_7(env=None):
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
    # 單元 10-7 專用工具：逐格 AST 定位＋固定變數覆寫沙盒對拍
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
        return any(k in head for k in ("10.7.1", "10.7.2", "10.7.3", "10.7.4", "10.7.5", "10.7.6"))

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

    def _has_aug_bitor(cell):
        return any(isinstance(n, ast.AugAssign) and isinstance(n.op, ast.BitOr) for n in ast.walk(cell["tree"]))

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
        pairs = {list: ("[", "]"), set: ("{", "}"), dict: ("{", "}")}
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
        if g.get("demo_grp") == {1, 2, 3, 4, 5} and g.get("demo_grp_b") == {4, 5, 6, 7, 8}:
            return True, "已執行範例 10.7.1（集合四大運算預覽）！"
        return False, "請執行上方『10.7.1 範例』儲存格。"

    def _chk_ex2(g):
        if g.get("demo_bhnrs") == {"Alice", "Charlie"} and g.get("demo_athr") == {"Alice", "Charlie"} and g.get("demo_nmtch") == set():
            return True, "已執行範例 10.7.2（交集篩選）！"
        return False, "請執行上方『10.7.2 範例』儲存格。"

    def _chk_ex3(g):
        if isinstance(g.get("demo_acli"), set) and len(g.get("demo_acli")) == 6 and g.get("demo_rpl") == {"VIP_01", "VIP_02", "VIP_03"}:
            return True, "已執行範例 10.7.3（聯集與就地聯集 |=）！"
        return False, "請執行上方『10.7.3 範例』儲存格。"

    def _chk_ex4(g):
        if g.get("demo_pstu") == {"Alice", "Charlie", "Eva"}:
            return True, "已執行範例 10.7.4（差集過濾與方向性）！"
        return False, "請執行上方『10.7.4 範例』儲存格。"

    def _chk_ex5(g):
        if g.get("demo_dfls") == {"readme.md", "styles.css", "logo.png"}:
            return True, "已執行範例 10.7.5（對稱差 ^ Diff）！"
        return False, "請執行上方『10.7.5 範例』儲存格。"

    def _chk_ex6(g):
        if g.get("demo_aqlfd") is True and g.get("demo_bqlfd") is False and g.get("demo_mskll") == {"SQL"}:
            return True, "已執行範例 10.7.6（子集判定與差集缺口）！"
        return False, "請執行上方『10.7.6 範例』儲存格。"

    # --------------------------------------------------------------------------
    # 填空題（6 題共 25 分）
    # --------------------------------------------------------------------------
    def _chk_fill1(g):
        if g.get("cmmn_crss") != {"Python"} or g.get("allcrss107") != {"Python", "Math", "English", "Music", "Physics"}:
            return False, "請補齊交集 & 與聯集 | 運算子。"
        cell = _find_cell("10.7.1 填空", lambda c: "cmmn_crss" in c["unparsed"] and "allcrss107" in c["unparsed"])
        if cell is not None and not (_has_node(cell, ast.BitAnd) and _has_node(cell, ast.BitOr)):
            return False, "請使用集合運算子 & 與 |。"
        return True, "交集與聯集填空正確！"

    def _chk_fill2(g):
        if g.get("cmmn_prms") != {7, 11, 17}:
            return False, "請使用 & 計算 sample_ns & primes。"
        cell = _find_cell("10.7.2 填空", lambda c: "cmmn_prms" in c["unparsed"])
        if cell is not None and not _has_node(cell, ast.BitAnd):
            return False, "請使用交集運算子 &。"
        return True, "公共質數交集填空正確！"

    def _chk_fill3(g):
        if g.get("mrgd_cntc") != {"0911-111", "0922-222", "0933-333"}:
            return False, "請使用 | 計算 sm1_cntc | sm2_cntc。"
        cell = _find_cell("10.7.3 填空", lambda c: "mrgd_cntc" in c["unparsed"])
        if cell is not None and not _has_node(cell, ast.BitOr):
            return False, "請使用聯集運算子 |。"
        return True, "聯絡人聯集合併填空正確！"

    def _chk_fill4(g):
        if g.get("avlb_itms") != {"item_A", "item_C"}:
            return False, "請使用 - 計算 all_ctlg - out_stck。"
        cell = _find_cell("10.7.4 填空", lambda c: "avlb_itms" in c["unparsed"])
        if cell is not None and not _has_node(cell, ast.Sub):
            return False, "請使用差集運算子 -。"
        return True, "現貨差集篩選填空正確！"

    def _chk_fill5(g):
        if g.get("one_sport") != {"Alex", "David"}:
            return False, "請使用 ^ 計算 swimmers ^ runners。"
        cell = _find_cell("10.7.5 填空", lambda c: "one_sport" in c["unparsed"])
        if cell is not None and not _has_node(cell, ast.BitXor):
            return False, "請使用對稱差運算子 ^。"
        return True, "單項運動選手對稱差填空正確！"

    def _chk_fill6(g):
        if g.get("can_craft") is not True:
            return False, "請使用 <= 檢查 recipe <= my_bckp。"
        cell = _find_cell("10.7.6 填空", lambda c: "can_craft" in c["unparsed"])
        if cell is not None and not _has_node(cell, ast.LtE):
            return False, "請使用子集運算子 <=。"
        return True, "調配材料子集檢查填空正確！"

    # --------------------------------------------------------------------------
    # 練習題（6 題共 25 分，全部固定變數覆寫沙盒對拍）
    # --------------------------------------------------------------------------
    def _chk_prac1(g):
        cell = _find_cell("10.7.1 練習", lambda c: "club_a" in c["unparsed"] and "club_b" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.7.1 練習題：兩班共同興趣社團人數統計』。"
        cases = [
            ({"club_a": ["Chess", "Robotics", "Drama"], "club_b": ["Robotics", "Music", "Chess", "Art"]}, (["Chess", "Robotics"], 5)),
            ({"club_a": ["Basketball", "Baseball"], "club_b": ["Tennis", "Soccer"]}, ([], 4)),
        ]
        for ov, (exp_lst, exp_cnt) in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) < 2 or _extract_literal_from_line(lines[0], list) != exp_lst or _extract_ints(lines[1]) != [exp_cnt]:
                return False, f"輸出不符，預期：{exp_lst!r} / {exp_cnt}。"
        return True, "兩班共同興趣社團統計通過！"

    def _chk_prac2(g):
        cell = _find_cell("10.7.2 練習", lambda c: "stdn_cncl" in c["unparsed"] and "gtr_clb" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.7.2 練習題：跨社團共同核心幹部篩選器』。"
        if not _has_node(cell, ast.BitAnd):
            return False, "請使用集合交集運算子 &。"
        cases = [
            ({"stdn_cncl": ["Alice", "Bob", "Ken"], "gtr_clb": ["Ken", "Mary", "Alice"]}, ["Alice", "Ken"]),
            ({"stdn_cncl": ["Leo", "Zoe"], "gtr_clb": ["Sam", "Amy"]}, "無共同幹部"),
        ]
        for ov, exp in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if isinstance(exp, str):
                if not lines or exp not in lines[-1]:
                    return False, f"無交集時預期輸出 '{exp}'。"
            else:
                if not lines or _extract_literal_from_line(lines[-1], list) != exp:
                    return False, f"雙棲幹部不符，預期：{exp!r}。"
        return True, "跨社團共同幹部篩選器通過！"

    def _chk_prac3(g):
        cell = _find_cell("10.7.3 練習", lambda c: "box1" in c["unparsed"] and "box2" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.7.3 練習題：多組抽獎箱號碼彙整總管』。"
        if not _has_node(cell, ast.BitOr):
            return False, "請使用聯集運算子 |。"
        cases = [
            ({"box1": [10, 25, 30], "box2": [25, 40], "box3": [10, 50]}, (5, [10, 25, 30, 40, 50])),
            ({"box1": [7, 7, 7], "box2": [7], "box3": [77]}, (2, [7, 77])),
        ]
        for ov, (exp_cnt, exp_lst) in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) < 2 or _extract_ints(lines[0]) != [exp_cnt] or _extract_literal_from_line(lines[1], list) != exp_lst:
                return False, f"輸出不符，預期：{exp_cnt} / {exp_lst!r}。"
        return True, "抽獎箱號碼聯集彙整通過！"

    def _chk_prac4(g):
        cell = _find_cell("10.7.4 練習", lambda c: "rgst_lst" in c["unparsed"] and "paid_list" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.7.4 練習題：未繳費名冊催繳通知器』。"
        if not _has_node(cell, ast.Sub):
            return False, "請使用集合差集運算子 -。"
        cases = [
            ({"rgst_lst": ["Tom", "Jerry", "Spike", "Tyke"], "paid_list": ["Jerry", "Tyke"]}, (2, ["Spike", "Tom"])),
            ({"rgst_lst": ["Alice", "Bob"], "paid_list": ["Bob", "Alice"]}, (0, [])),
        ]
        for ov, (exp_cnt, exp_lst) in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) < 2 or _extract_ints(lines[0]) != [exp_cnt] or _extract_literal_from_line(lines[1], list) != exp_lst:
                return False, f"催繳結果不符，預期：{exp_cnt} / {exp_lst!r}。"
        return True, "未繳費名冊催繳通知器通過！"

    def _chk_prac5(g):
        cell = _find_cell("10.7.5 練習", lambda c: "sys_rcrd" in c["unparsed"] and "ppr_rcrd" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.7.5 練習題：兩份名冊不一致名單檢測機』。"
        if not _has_node(cell, ast.BitXor):
            return False, "請使用對稱差運算子 ^。"
        cases = [
            ({"sys_rcrd": ["A101", "A102", "A103"], "ppr_rcrd": ["A102", "A103", "A104"]}, (2, ["A101", "A104"])),
            ({"sys_rcrd": ["ID1", "ID2"], "ppr_rcrd": ["ID2", "ID1"]}, (0, [])),
        ]
        for ov, (exp_cnt, exp_lst) in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) < 2 or _extract_ints(lines[0]) != [exp_cnt] or _extract_literal_from_line(lines[1], list) != exp_lst:
                return False, f"不一致名單不符，預期：{exp_cnt} / {exp_lst!r}。"
        return True, "兩份名冊不一致名單檢測機通過！"

    def _chk_prac6(g):
        cell = _find_cell("10.7.6 練習", lambda c: "rqrd_kys" in c["unparsed"] and "advn_bag" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.7.6 練習題：任務必備道具背包齊全檢驗器』。"
        if not (_has_node(cell, ast.LtE) or _has_call(cell, "issubset")):
            return False, "請使用 <= 或 .issubset() 檢查子集關係。"
        cases = [
            ({"rqrd_kys": {"RED", "BLUE", "GOLD"}, "advn_bag": ["GOLD", "POTION", "BLUE", "RED", "SWORD"]}, "大門開啟"),
            ({"rqrd_kys": {"RED", "BLUE", "GOLD"}, "advn_bag": ["GOLD", "POTION", "SILVER"]}, ["BLUE", "RED"]),
        ]
        for ov, exp in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if isinstance(exp, str):
                if not lines or exp not in lines[-1]:
                    return False, f"齊全時預期輸出 '{exp}'。"
            else:
                if not lines or "缺少鑰匙" not in lines[-1] or _extract_literal_from_line(lines[-1], list) != exp:
                    return False, f"不齊全時預期：缺少鑰匙: {exp!r}。"
        return True, "道具背包齊全檢驗器通過！"

    # --------------------------------------------------------------------------
    # 挑戰題（6 題共 25 分，全部固定變數覆寫沙盒對拍）
    # --------------------------------------------------------------------------
    def _chk_chal1(g):
        cell = _find_cell("10.7.1 挑戰", lambda c: "set1" in c["unparsed"] and "set2" in c["unparsed"] and "set3" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.7.1 挑戰題：三集合連鎖交集運算』。"
        if not _has_node(cell, ast.BitAnd):
            return False, "請使用 & 進行三集合連鎖交集。"
        cases = [
            ({"set1": {1, 2, 3, 4, 5, 6}, "set2": {2, 4, 6, 8, 10}, "set3": {3, 4, 5, 6, 7}}, [4, 6]),
            ({"set1": {1, 2, 3}, "set2": {2, 4}, "set3": {2, 5}}, [2]),
        ]
        for ov, exp_lst in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not any(_extract_literal_from_line(ln, list) == exp_lst for ln in lines):
                return False, f"三集合共有元素不符，預期：{exp_lst!r}。"
        return True, "三集合連鎖交集挑戰通過！"

    def _chk_chal2(g):
        cell = _find_cell("10.7.2 挑戰", lambda c: "dy1" in c["unparsed"] and "dy2" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.7.2 挑戰題：全勤模範生連續交集篩選』。"
        cases = [
            ({"dy1": ["A", "B", "C", "D", "E"], "dy2": ["B", "C", "D", "F"], "day3": ["A", "C", "D", "E"]}, ["C", "D"]),
            ({"dy1": ["X", "Y"], "dy2": ["X", "Z"], "day3": ["X", "W"]}, ["X"]),
        ]
        for ov, exp_lst in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not any(_extract_literal_from_line(ln, list) == exp_lst for ln in lines):
                return False, f"全勤名單不符，預期：{exp_lst!r}。"
        return True, "全勤模範生連續交集挑戰通過！"

    def _chk_chal3(g):
        cell = _find_cell("10.7.3 挑戰", lambda c: "wk_vstr" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.7.3 挑戰題：累計七日訪客動態擴充模擬』。"
        if not (_has_aug_bitor(cell) or _has_call(cell, "update")):
            return False, "請使用 |= 或 .update() 累計每日訪客。"
        cases = [
            ({"wk_vstr": [["u1", "u2"], ["u2", "u3"], ["u1", "u4"], ["u5"], ["u3", "u5"], ["u6"], ["u2", "u7"]]}, 7),
            ({"wk_vstr": [["a", "b"], ["b", "c"], ["c", "d"]]}, 4),
        ]
        for ov, exp_cnt in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != [exp_cnt]:
                return False, f"整週相異訪客人數不符，預期：{exp_cnt}。"
        return True, "七日訪客動態擴充模擬通過！"

    def _chk_chal4(g):
        cell = _find_cell("10.7.4 挑戰", lambda c: "r1" in c["unparsed"] and "r2" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.7.4 挑戰題：雙向差集互查』。"
        if not _has_node(cell, ast.Sub):
            return False, "請使用差集運算子 -。"
        cases = [
            ({"r1": {"A", "B", "C", "D"}, "r2": {"C", "D", "E", "F"}}, (["A", "B"], ["E", "F"])),
            ({"r1": {"X", "Y"}, "r2": {"Y", "Z"}}, (["X"], ["Z"])),
        ]
        for ov, (exp1, exp2) in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) < 2 or _extract_literal_from_line(lines[0], list) != exp1 or _extract_literal_from_line(lines[1], list) != exp2:
                return False, f"雙向差集結果不符，預期：{exp1!r} / {exp2!r}。"
        return True, "雙向差集互查挑戰通過！"

    def _chk_chal5(g):
        cell = _find_cell("10.7.5 挑戰", lambda c: "set_b107" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.7.5 挑戰題：驗證對稱差的兩種等價公式』。"
        needed = (ast.BitXor, ast.BitOr, ast.BitAnd, ast.Sub, ast.Eq)
        if not all(_has_node(cell, nt) for nt in needed):
            return False, "請同時實作 ^ 與 (|)-( &) 兩種方式，並以 == 驗證等價！"
        cases = [
            ({"set": {1, 2, 3, 4, 5}, "set_b107": {4, 5, 6, 7}}, {1, 2, 3, 6, 7}),
            ({"set": {10, 20}, "set_b107": {20, 30}}, {10, 30}),
        ]
        for ov, exp_set in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            has_set = any(_extract_literal_from_line(ln, set) == exp_set for ln in lines)
            has_true = any("True" in ln for ln in lines)
            if not (has_set and has_true):
                return False, f"預期輸出包含對稱差集合 {exp_set!r} 與 True。"
        return True, "對稱差等價公式驗證通過！"

    def _chk_chal6(g):
        cell = _find_cell("10.7.6 挑戰", lambda c: "standard" in c["unparsed"] and "cndd_outs" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.7.6 挑戰題：多位求職者資格符合統計』。"
        if not (_has_node(cell, ast.LtE) or _has_call(cell, "issubset")):
            return False, "請使用 <= 或 .issubset() 檢查是否符合標準。"
        cases = [
            ({"standard": {"T1", "T2", "T3"}, "cndd_outs": [["T1", "T2", "T3", "T4"], ["T1", "T3"], ["T2", "T3", "T1"], ["T4", "T5"]]}, 2),
            ({"standard": {"A", "B"}, "cndd_outs": [["A"], ["A", "B", "C"], ["B"]]}, 1),
        ]
        for ov, exp_cnt in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != [exp_cnt]:
                return False, f"符合標準考生人數不符，預期：{exp_cnt}。"
        return True, "多位求職者資格符合統計通過！"

    test_cases = [
        ("10-7-1", "範例題", "集合四大運算全景預覽", 5, ["demo_grp", "demo_grp_b"], _chk_ex1),
        ("10-7-1", "填空題", "計算選修課程交集與聯集", 5, ["cmmn_crss", "allcrss107"], _chk_fill1),
        ("10-7-1", "練習題", "兩班共同興趣社團統計", 5, [], _chk_prac1),
        ("10-7-1", "挑戰題", "三集合連鎖交集運算", 5, [], _chk_chal1),

        ("10-7-2", "範例題", "學期雙滿分交集篩選", 4, ["demo_bhnrs", "demo_athr", "demo_nmtch"], _chk_ex2),
        ("10-7-2", "填空題", "求兩數列公共質數交集", 4, ["cmmn_prms"], _chk_fill2),
        ("10-7-2", "練習題", "跨社團共同核心幹部篩選", 4, [], _chk_prac2),
        ("10-7-2", "挑戰題", "全勤模範生連續交集篩選", 4, [], _chk_chal2),

        ("10-7-3", "範例題", "分店會員聯集與就地更新", 4, ["demo_acli", "demo_rpl"], _chk_ex3),
        ("10-7-3", "填空題", "合併兩組電話號碼通訊錄", 4, ["mrgd_cntc"], _chk_fill3),
        ("10-7-3", "練習題", "多組抽獎箱號碼彙整", 4, [], _chk_prac3),
        ("10-7-3", "挑戰題", "累計七日訪客動態擴充", 4, [], _chk_chal3),

        ("10-7-4", "範例題", "黑名單過濾與差集方向性", 4, ["demo_pstu"], _chk_ex4),
        ("10-7-4", "填空題", "庫存商品缺貨篩選", 4, ["avlb_itms"], _chk_fill4),
        ("10-7-4", "練習題", "未繳費名冊催繳通知器", 4, [], _chk_prac4),
        ("10-7-4", "挑戰題", "雙向差集互查", 4, [], _chk_chal4),

        ("10-7-5", "範例題", "兩次檔案清單差異比對", 4, ["demo_dfls"], _chk_ex5),
        ("10-7-5", "填空題", "篩選只參加單一運動選手", 4, ["one_sport"], _chk_fill5),
        ("10-7-5", "練習題", "兩份名冊不一致名單檢測", 4, [], _chk_prac5),
        ("10-7-5", "挑戰題", "驗證對稱差兩種等價公式", 4, [], _chk_chal5),

        ("10-7-6", "範例題", "工程師職缺技能審查", 4, ["demo_aqlfd", "demo_bqlfd", "demo_mskll"], _chk_ex6),
        ("10-7-6", "填空題", "藥水調配材料完整度檢查", 4, ["can_craft"], _chk_fill6),
        ("10-7-6", "練習題", "道具背包齊全檢驗器", 4, [], _chk_prac6),
        ("10-7-6", "挑戰題", "多位求職者資格符合統計", 4, [], _chk_chal6),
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
        badge = '🏆 完美滿分！你已經徹底攻克集合代數運算核心技術，具備 APCS 實戰高手水準！'
    elif total_score >= 80:
        badge = '🌟 優秀！觀念掌握非常扎實，稍微細心檢查即可登峰造極！'
    elif total_score >= 60:
        badge = '👍 及格！基本概念已建立，建議複習未通過的題目加強熟悉度！'
    else:
        badge = '💪 請再接再厲！建議回到上方微型階梯逐題操作並執行程式碼！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 10-7：集合代數運算子與范氏圖解題實戰 —— 自動評分報告")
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
        "unit": "10-7",
        "unit_title": "集合代數運算子與范氏圖解題實戰",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_10_7.py",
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
auto_grade_unit_10_7()

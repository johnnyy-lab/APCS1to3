# ==============================================================================
# 🧪 《PythAPCS123》單元 10-6：集合特性、建立與元素操作 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_10_6.py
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
NOTEBOOK_FILE = "PythAPCS123_10-6_set_creation_and_operations.ipynb"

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


def auto_grade_unit_10_6(env=None):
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
    # 單元 10-6 專用工具：逐格 AST 定位＋固定變數覆寫沙盒對拍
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
        return any(k in head for k in ("10.6.1", "10.6.2", "10.6.3", "10.6.4", "10.6.5", "10.6.6"))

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

    def _count_call(cell, func_name):
        cnt = 0
        for node in ast.walk(cell["tree"]):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id == func_name:
                    cnt += 1
                elif isinstance(node.func, ast.Attribute) and node.func.attr == func_name:
                    cnt += 1
        return cnt

    def _has_node(cell, node_type):
        return any(isinstance(node, node_type) for node in ast.walk(cell["tree"]))

    def _has_set_usage(cell):
        return _has_node(cell, ast.Set) or _has_node(cell, ast.SetComp) or _has_call(cell, "set")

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
        if g.get("demo_nsset") == {1, 2, 3, 4, 5, 6, 9}:
            return True, "已執行範例 10.6.1（集合天然去重與無序特性）！"
        return False, "請執行上方『10.6.1 範例』儲存格。"

    def _chk_ex2(g):
        if type(g.get("demo_fkset")) is dict and g.get("demo_fkset") == {} and g.get("demo_rlset") == {100}:
            return True, "已執行範例 10.6.2（空字典 vs 空集合）！"
        return False, "請執行上方『10.6.2 範例』儲存格。"

    def _chk_ex3(g):
        if g.get("demo_dsc") == {78, 85, 90, 92} and g.get("demo_suniq") == [78, 85, 90, 92]:
            return True, "已執行範例 10.6.3（串列一秒去重）！"
        return False, "請執行上方『10.6.3 範例』儲存格。"

    def _chk_ex4(g):
        if g.get("demo_ausrs") == {"Alice", "Charlie", "David"}:
            return True, "已執行範例 10.6.4（add 與 discard 安全操作）！"
        return False, "請執行上方『10.6.4 範例』儲存格。"

    def _chk_ex5(g):
        if g.get("demo_evnsq") == {4, 16, 36, 64, 100} and g.get("demo_wlngt") == {3, 4, 5, 6}:
            return True, "已執行範例 10.6.5（集合生成式）！"
        return False, "請執行上方『10.6.5 範例』儲存格。"

    def _chk_ex6(g):
        if g.get("demo_obst") == {(1, 2), (3, 4), (0, 0)}:
            return True, "已執行範例 10.6.6（座標元組集合）！"
        return False, "請執行上方『10.6.6 範例』儲存格。"

    # --------------------------------------------------------------------------
    # 填空題（6 題共 25 分）
    # --------------------------------------------------------------------------
    def _chk_fill1(g):
        if type(g.get("fruits_set")) is not set or g.get("fruits_set") != {"apple", "banana"}:
            return False, "請補齊 fruits_set = {'apple', 'banana', 'apple'}。"
        cell = _find_cell("10.6.1 填空", lambda c: "fruits_set" in c["unparsed"])
        if cell is not None and not _has_node(cell, ast.Set):
            return False, "請使用大括號宣告集合。"
        return True, "集合宣告與去重填空正確！"

    def _chk_fill2(g):
        if type(g.get("lcky_ns")) is not set or g.get("lcky_ns") != {7, 77}:
            return False, "請補齊 lcky_ns = set()。"
        cell = _find_cell("10.6.2 填空", lambda c: "lcky_ns" in c["unparsed"])
        if cell is not None and not _has_call(cell, "set"):
            return False, "請使用 set() 建立空集合。"
        return True, "空集合宣告填空正確！"

    def _chk_fill3(g):
        if g.get("vis_cnt") != 3:
            return False, "請補齊 vis_cnt = len(set(chck_lgs))。"
        cell = _find_cell("10.6.3 填空", lambda c: "vis_cnt" in c["unparsed"] and "chck_lgs" in c["unparsed"])
        if cell is not None and not (_has_call(cell, "set") and _has_call(cell, "len")):
            return False, "請使用 len(set(chck_lgs))。"
        return True, "不重複打卡人數填空正確！"

    def _chk_fill4(g):
        if g.get("mmbr106") != {"user1", "user2", "user3"}:
            return False, "請保留 mmbr106 初始集合並呼叫 mmbr106.discard(tg106)。"
        cell = _find_cell("10.6.4 填空", lambda c: "mmbr106" in c["unparsed"] and "tg106" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.6.4 填空題』儲存格（將 ___ 替換為 discard）。"
        if not _has_call(cell, "discard"):
            return False, "請呼叫 mmbr106.discard(tg106) 安全移除成員！"
        return True, "discard() 安全移除填空正確！"

    def _chk_fill5(g):
        if g.get("hgh_sc") != {72, 88, 95}:
            return False, "請補齊集合生成式條件 s > 50。"
        cell = _find_cell("10.6.5 填空", lambda c: "hgh_sc" in c["unparsed"] and "sc106" in c["unparsed"])
        if cell is not None and not _has_node(cell, ast.SetComp):
            return False, "請使用集合生成式完成。"
        return True, "集合生成式篩選填空正確！"

    def _chk_fill6(g):
        if g.get("vstd_crds") != {(0, 0), (1, 0)}:
            return False, "請將 strt_pt 與 next_point 加入 vstd_crds。"
        cell = _find_cell("10.6.6 填空", lambda c: "vstd_crds" in c["unparsed"] and "strt_pt" in c["unparsed"])
        if cell is not None and _count_call(cell, "add") < 2:
            return False, "請使用兩次 .add(...) 加入座標元組。"
        return True, "座標元組標記填空正確！"

    # --------------------------------------------------------------------------
    # 練習題（6 題共 25 分，全部固定變數覆寫沙盒對拍）
    # --------------------------------------------------------------------------
    def _chk_prac1(g):
        cell = _find_cell("10.6.1 練習", lambda c: "wrd106" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.6.1 練習題：相異字元統計器』。"
        if not _has_set_usage(cell):
            return False, "請使用集合統計相異字母。"
        cases = [({"wrd106": "banana"}, 3), ({"wrd106": "mississippi"}, 4)]
        for ov, exp in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != [exp]:
                return False, f"相異字母數不符，預期：{exp}。"
        return True, "相異字元統計器通過！"

    def _chk_prac2(g):
        cell = _find_cell("10.6.2 練習", lambda c: "strm_dt" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.6.2 練習題：動態收集非負整數集合』。"
        if not _has_call(cell, "set"):
            return False, "請使用 set() 建立空集合。"
        cases = [
            ({"strm_dt": [5, -2, 10, 5, 0, -8, 10, 3]}, 4),
            ({"strm_dt": [-5, -10, -1]}, 0),
        ]
        for ov, exp in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != [exp]:
                return False, f"相異非負整數個數不符，預期：{exp}。"
        return True, "動態收集非負整數集合通過！"

    def _chk_prac3(g):
        cell = _find_cell("10.6.3 練習", lambda c: "data_list" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.6.3 練習題：相異整數計數與純度檢測』。"
        cases = [
            ({"data_list": [10, 20, 30, 40, 50]}, (5, "純淨無重複")),
            ({"data_list": [1, 2, 3, 2, 1]}, (3, "包含重複項")),
        ]
        for ov, (exp_cnt, exp_lbl) in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) < 2 or _extract_ints(lines[0]) != [exp_cnt] or exp_lbl not in lines[1]:
                return False, f"輸出不符，預期：{exp_cnt} / {exp_lbl}。"
        return True, "相異整數計數與純度檢測通過！"

    def _chk_prac4(g):
        cell = _find_cell("10.6.4 練習", lambda c: "actions" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.6.4 練習題：動態聊天室在線名冊維護器』。"
        if not (_has_call(cell, "add") and _has_call(cell, "discard")):
            return False, "請同時使用 .add() 與 .discard() 維護名冊。"
        cases = [
            ({"actions": [("IN", "Tom"), ("IN", "Jerry"), ("OUT", "Tom"), ("IN", "Spike")]}, (2, ["Jerry", "Spike"])),
            ({"actions": [("IN", "A"), ("OUT", "B"), ("OUT", "A")]}, (0, [])),
        ]
        for ov, (exp_cnt, exp_lst) in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) < 2 or _extract_ints(lines[0]) != [exp_cnt] or _extract_literal_from_line(lines[1], list) != exp_lst:
                return False, f"在線名冊不符，預期：{exp_cnt} / {exp_lst!r}。"
        return True, "動態聊天室在線名冊維護器通過！"

    def _chk_prac5(g):
        cell = _find_cell("10.6.5 練習", lambda c: "text_words" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.6.5 練習題：相異字串首字母集合提取器』。"
        if not _has_node(cell, ast.SetComp):
            return False, "請使用集合生成式完成。"
        cases = [
            ({"text_words": ["apple", "an", "banana", "bear", "at", "cat"]}, ["A", "B", "C"]),
            ({"text_words": ["go", "python", "java", "php"]}, ["J", "P"]),
        ]
        for ov, exp_lst in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not any(_extract_literal_from_line(ln, list) == exp_lst for ln in lines):
                return False, f"首字母清單不符，預期：{exp_lst!r}。"
        return True, "相異字串首字母集合提取器通過！"

    def _chk_prac6(g):
        cell = _find_cell("10.6.6 練習", lambda c: "pth_pt" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.6.6 練習題：網格足跡重複踩踏偵測機』。"
        cases = [
            ({"pth_pt": [(0, 0), (0, 1), (1, 1), (0, 1), (2, 2)]}, "(0, 1)"),
            ({"pth_pt": [(1, 1), (1, 2), (1, 3)]}, "全程無重複踩踏"),
        ]
        for ov, exp_sub in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            if exp_sub not in out:
                return False, f"偵測結果不符，預期包含 '{exp_sub}'。"
        return True, "網格足跡重複踩踏偵測機通過！"

    # --------------------------------------------------------------------------
    # 挑戰題（6 題共 25 分，全部固定變數覆寫沙盒對拍）
    # --------------------------------------------------------------------------
    def _chk_chal1(g):
        cell = _find_cell("10.6.1 挑戰", lambda c: "raw_set" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.6.1 挑戰題：相異整數極值跨距計算』。"
        if not (_has_call(cell, "max") and _has_call(cell, "min")):
            return False, "請使用 max() 與 min() 計算全距跨距。"
        cases = [
            ({"raw_set": {15, 8, 23, 8, 42, 15, 4}}, (38, 5)),
            ({"raw_set": {10, 30, 10, 20}}, (20, 3)),
        ]
        for ov, (exp_span, exp_cnt) in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) < 2 or _extract_ints(lines[0]) != [exp_span] or _extract_ints(lines[1]) != [exp_cnt]:
                return False, f"輸出不符，預期跨距 {exp_span}、相異數值量 {exp_cnt}。"
        return True, "相異整數極值跨距計算通過！"

    def _chk_chal2(g):
        cell = _find_cell("10.6.2 挑戰", lambda c: "raw_chars" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.6.2 挑戰題：連續字母遇到哨兵字元停機收集』。"
        if not _has_node(cell, ast.Break):
            return False, "請在遇到哨兵字元 'X' 時使用 break 立即終止收集！"
        cases = [
            ({"raw_chars": ["A", "B", "A", "C", "X", "D", "B"]}, (3, {"A", "B", "C"})),
            ({"raw_chars": ["M", "N", "X", "Z"]}, (2, {"M", "N"})),
        ]
        for ov, (exp_cnt, exp_set) in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) < 2 or _extract_ints(lines[0]) != [exp_cnt] or _extract_literal_from_line(lines[1], set) != exp_set:
                return False, f"收集結果不符，預期：{exp_cnt} / {exp_set!r}。"
        return True, "哨兵字元停機收集挑戰通過！"

    def _chk_chal3(g):
        cell = _find_cell("10.6.3 挑戰", lambda c: "lst_b" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.6.3 挑戰題：兩組輸入相異總個數合併比較』。"
        if not (_has_call(cell, "set") and _has_call(cell, "sorted")):
            return False, "請使用 set() 去重與 sorted() 排序輸出。"
        cases = [
            ({"lst": ["Math", "English", "Physics"], "lst_b": ["Art", "Math", "Music"]}, (5, ["Art", "English", "Math", "Music", "Physics"])),
            ({"lst": ["A", "B"], "lst_b": ["B", "C"]}, (3, ["A", "B", "C"])),
        ]
        for ov, (exp_cnt, exp_lst) in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) < 2 or _extract_ints(lines[0]) != [exp_cnt] or _extract_literal_from_line(lines[1], list) != exp_lst:
                return False, f"科目合併結果不符，預期：{exp_cnt} / {exp_lst!r}。"
        return True, "兩組相異科目合併挑戰通過！"

    def _chk_chal4(g):
        cell = _find_cell("10.6.4 挑戰", lambda c: "approved" in c["unparsed"] and "blck106" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.6.4 挑戰題：黑名單批次安全過濾』。"
        if not _has_call(cell, "discard"):
            return False, "請使用 .discard() 安全移除黑名單帳號。"
        cases = [
            ({"approved": {"id_1", "id_2", "id_3", "id_4", "id_5"}, "blck106": ["id_2", "id_999", "id_4"]}, (3, ["id_1", "id_3", "id_5"])),
            ({"approved": {"a", "b"}, "blck106": ["z", "a"]}, (1, ["b"])),
        ]
        for ov, (exp_cnt, exp_lst) in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) < 2 or _extract_ints(lines[0]) != [exp_cnt] or _extract_literal_from_line(lines[1], list) != exp_lst:
                return False, f"剩餘名單不符，預期：{exp_cnt} / {exp_lst!r}。"
        return True, "黑名單批次安全過濾通過！"

    def _chk_chal5(g):
        cell = _find_cell("10.6.5 挑戰", lambda c: "quote" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.6.5 挑戰題：英文句子中相異母音萃取』。"
        if not _has_node(cell, ast.SetComp):
            return False, "請使用單行集合生成式完成。"
        cases = [
            ({"quote": "The quick brown fox jumps over the lazy dog"}, (5, ["a", "e", "i", "o", "u"])),
            ({"quote": "Rhythm And Beets"}, (2, ["a", "e"])),
        ]
        for ov, (exp_cnt, exp_lst) in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) < 2 or _extract_ints(lines[0]) != [exp_cnt] or _extract_literal_from_line(lines[1], list) != exp_lst:
                return False, f"母音萃取不符，預期：{exp_cnt} / {exp_lst!r}。"
        return True, "相異母音集合生成式挑戰通過！"

    def _chk_chal6(g):
        cell = _find_cell("10.6.6 挑戰", lambda c: "raw_obst" in c["unparsed"] and "R106" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.6.6 挑戰題：稀疏障礙物跨界安全過濾』。"
        if not _has_node(cell, ast.SetComp):
            return False, "請使用集合生成式完成。"
        cases = [
            ({"raw_obst": {(0, 1), (5, 5), (-1, 2), (3, 2), (2, 8)}, "R106": 4, "C106": 4}, (2, [(0, 1), (3, 2)])),
            ({"raw_obst": {(1, 1), (2, 0), (0, 2)}, "R106": 2, "C106": 2}, (1, [(1, 1)])),
        ]
        for ov, (exp_cnt, exp_lst) in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) < 2 or _extract_ints(lines[0]) != [exp_cnt] or _extract_literal_from_line(lines[1], list) != exp_lst:
                return False, f"合法障礙物結果不符，預期：{exp_cnt} / {exp_lst!r}。"
        return True, "稀疏障礙物跨界安全過濾通過！"

    test_cases = [
        ("10-6-1", "範例題", "集合的天然去重與無序特性", 5, ["demo_nsset"], _chk_ex1),
        ("10-6-1", "填空題", "大括號宣告集合觀察去重", 5, ["fruits_set"], _chk_fill1),
        ("10-6-1", "練習題", "相異字元統計器", 5, [], _chk_prac1),
        ("10-6-1", "挑戰題", "相異整數極值跨距計算", 5, [], _chk_chal1),

        ("10-6-2", "範例題", "空字典 vs 空集合對比", 4, ["demo_fkset", "demo_rlset"], _chk_ex2),
        ("10-6-2", "填空題", "宣告真正的空集合 set()", 4, ["lcky_ns"], _chk_fill2),
        ("10-6-2", "練習題", "動態收集非負整數集合", 4, [], _chk_prac2),
        ("10-6-2", "挑戰題", "連續字母哨兵停機收集", 4, [], _chk_chal2),

        ("10-6-3", "範例題", "串列一秒去重與統計", 4, ["demo_dsc", "demo_suniq"], _chk_ex3),
        ("10-6-3", "填空題", "計算不重複打卡人數", 4, ["vis_cnt"], _chk_fill3),
        ("10-6-3", "練習題", "相異整數計數與純度檢測", 4, [], _chk_prac3),
        ("10-6-3", "挑戰題", "兩組輸入相異總個數合併", 4, [], _chk_chal3),

        ("10-6-4", "範例題", "add 與 discard 行為差異", 4, ["demo_ausrs"], _chk_ex4),
        ("10-6-4", "填空題", "使用 discard 安全移除", 4, ["mmbr106"], _chk_fill4),
        ("10-6-4", "練習題", "動態聊天室在線名冊維護", 4, [], _chk_prac4),
        ("10-6-4", "挑戰題", "黑名單批次安全過濾", 4, [], _chk_chal4),

        ("10-6-5", "範例題", "集合生成式篩選與去重", 4, ["demo_evnsq", "demo_wlngt"], _chk_ex5),
        ("10-6-5", "填空題", "挑選大於 50 的相異數值", 4, ["hgh_sc"], _chk_fill5),
        ("10-6-5", "練習題", "相異字串首字母提取器", 4, [], _chk_prac5),
        ("10-6-5", "挑戰題", "英文句子相異母音萃取", 4, [], _chk_chal5),

        ("10-6-6", "範例題", "合法座標元組集合", 4, ["demo_obst"], _chk_ex6),
        ("10-6-6", "填空題", "以元組標記已拜訪座標", 4, ["vstd_crds"], _chk_fill6),
        ("10-6-6", "練習題", "網格足跡重複踩踏偵測", 4, [], _chk_prac6),
        ("10-6-6", "挑戰題", "稀疏障礙物跨界安全過濾", 4, [], _chk_chal6),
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
        badge = '🏆 完美滿分！你已經徹底攻克集合核心技術，具備 APCS 實戰高手水準！'
    elif total_score >= 80:
        badge = '🌟 優秀！觀念掌握非常扎實，稍微細心檢查即可登峰造極！'
    elif total_score >= 60:
        badge = '👍 及格！基本概念已建立，建議複習未通過的題目加強熟悉度！'
    else:
        badge = '💪 請再接再厲！建議回到上方微型階梯逐題操作並執行程式碼！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 10-6：集合特性、建立與元素操作 —— 自動評分報告")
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
        "unit": "10-6",
        "unit_title": "集合特性、建立與元素操作",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_10_6.py",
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
auto_grade_unit_10_6()

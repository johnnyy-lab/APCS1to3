# ==============================================================================
# 🧪 《PythAPCS123》單元 10-8：雜湊容器綜合實戰：座標標記、稀疏網格與圖論前導 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_10_8.py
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
NOTEBOOK_FILE = "PythAPCS123_10-8_hash_containers_comprehensive_practice.ipynb"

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


def auto_grade_unit_10_8(env=None):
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
    # 單元 10-8 專用工具：逐格 AST 定位＋固定變數覆寫沙盒對拍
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
        return any(k in head for k in ("10.8.1", "10.8.2", "10.8.3", "10.8.4", "10.8.5", "10.8.6"))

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
        pairs = {list: ("[", "]"), set: ("{", "}"), dict: ("{", "}"), tuple: ("(", ")")}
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
        if g.get("demo_v108") == {(0, 0), (0, 1), (1, 1), (1, 0)}:
            return True, "已執行範例 10.8.1（機器人百萬地圖漫步）！"
        return False, "請執行上方『10.8.1 範例』儲存格。"

    def _chk_ex2(g):
        if g.get("demo_cgld") == 600:
            return True, "已執行範例 10.8.2（大地圖稀疏金幣收集）！"
        return False, "請執行上方『10.8.2 範例』儲存格。"

    def _chk_ex3(g):
        sg = g.get("demo_sgrph")
        if type(sg) is dict and len(sg) == 5 and set(sg.get("Alice", [])) == {"Bob", "David"}:
            return True, "已執行範例 10.8.3（社群好友網路圖建置）！"
        return False, "請執行上方『10.8.3 範例』儲存格。"

    def _chk_ex4(g):
        if g.get("demo_spckd") == [(-8, "Alice"), (-8, "Bob"), (-5, "Charlie"), (-3, "David")]:
            return True, "已執行範例 10.8.4（多準則排序榜單）！"
        return False, "請執行上方『10.8.4 範例』儲存格。"

    def _chk_ex5(g):
        if g.get("demo_fdplc") == "U105":
            return True, "已執行範例 10.8.5（首個重複訪客瞬間鎖定）！"
        return False, "請執行上方『10.8.5 範例』儲存格。"

    def _chk_ex6(g):
        if g.get("demo_bombs") == {(1, 1), (3, 3)} and g.get("demo_trgg") == {(2, 3), (5, 5)}:
            return True, "已執行範例 10.8.6（APCS g276 炸彈引爆原型）！"
        return False, "請執行上方『10.8.6 範例』儲存格。"

    # --------------------------------------------------------------------------
    # 填空題（6 題共 25 分）
    # --------------------------------------------------------------------------
    def _chk_fill1(g):
        if g.get("vstd_pt") != {(3, 5)}:
            return False, "請將 (start_r, start_c) 加入 vstd_pt。"
        cell = _find_cell("10.8.1 填空", lambda c: "vstd_pt" in c["unparsed"])
        if cell is not None and not _has_call(cell, "add"):
            return False, "請呼叫 vstd_pt.add((start_r, start_c))。"
        return True, "起點座標元組標記填空正確！"

    def _chk_fill2(g):
        if g.get("res1") != "FLAG_A" or g.get("res2") != "EMPTY":
            return False, "請使用 world_map.get((12, 34), 'EMPTY') 與 world_map.get((0, 0), 'EMPTY')。"
        cell = _find_cell("10.8.2 填空", lambda c: "world_map" in c["unparsed"])
        if cell is not None and not _has_call(cell, "get"):
            return False, "請使用 .get() 方法查詢稀疏地圖。"
        return True, "稀疏地圖讀取填空正確！"

    def _chk_fill3(g):
        if g.get("flgh_grph") != {"TPE": ["NRT", "BKK"], "NRT": ["LAX"]}:
            return False, "請在 flgh_grph[src].append(___) 中填入 dst。"
        cell = _find_cell("10.8.3 填空", lambda c: "flgh_grph" in c["unparsed"])
        if cell is not None and not _has_call(cell, "append"):
            return False, "請使用 .append(dst) 建立有向邊。"
        return True, "單向有向圖建置填空正確！"

    def _chk_fill4(g):
        if g.get("stck_tpls") != [(15, "pen"), (40, "book"), (25, "eraser")] or g.get("srt_stck") != [(40, "book"), (25, "eraser"), (15, "pen")]:
            return False, "請補齊 stck_tpls = [(qty, item) for item, qty in stock_dict.items()]。"
        return True, "庫存降序排行填空正確！"

    def _chk_fill5(g):
        if g.get("fstrptchr") != "c":
            return False, "請補齊 if ch in seen_chars: 與 seen_chars.add(ch)。"
        cell = _find_cell("10.8.5 填空", lambda c: "seen_chars" in c["unparsed"])
        if cell is not None and not _has_node(cell, ast.Break):
            return False, "找到第一個重複字母時請使用 break 結束。"
        return True, "首個重複字母偵測填空正確！"

    def _chk_fill6(g):
        if g.get("grp_cnt") != 2 or g.get("vstd8") != {0, 1, 2, 3, 4}:
            return False, "請補齊 while curr not in vstd8:、vstd8.add(curr) 與 curr = frnd[curr]。"
        cell = _find_cell("10.8.6 填空", lambda c: "vstd8" in c["unparsed"] and "frnd" in c["unparsed"])
        if cell is not None and not _has_node(cell, ast.While):
            return False, "請使用 while 迴圈走訪朋友圈環。"
        return True, "APCS c291 朋友圈標記填空正確！"

    # --------------------------------------------------------------------------
    # 練習題（6 題共 25 分，全部固定變數覆寫沙盒對拍）
    # --------------------------------------------------------------------------
    def _chk_prac1(g):
        cell = _find_cell("10.8.1 練習", lambda c: "pth108" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.8.1 練習題：探險家足跡覆蓋統計』。"
        cases = [
            ({"pth108": [(1, 0), (1, 0), (0, 1), (-1, 0)]}, (5, (1, 1))),
            ({"pth108": [(0, 1), (0, -1), (0, 1), (0, -1)]}, (2, (0, 0))),
        ]
        for ov, (exp_cnt, exp_pt) in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) < 2 or _extract_ints(lines[0]) != [exp_cnt] or _extract_literal_from_line(lines[1], tuple) != exp_pt:
                return False, f"輸出不符，預期：{exp_cnt} / {exp_pt!r}。"
        return True, "探險家足跡覆蓋統計通過！"

    def _chk_prac2(g):
        cell = _find_cell("10.8.2 練習", lambda c: "pcs_dt" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.8.2 練習題：稀疏棋盤子力總價值計算器』。"
        cases = [
            ({"pcs_dt": [((1, 2), 5), ((3, 4), 9), ((1, 2), 3)]}, (2, 17)),
            ({"pcs_dt": [((0, 0), 10), ((100, 100), 20)]}, (2, 30)),
        ]
        for ov, (exp_cnt, exp_tot) in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) < 2 or _extract_ints(lines[0]) != [exp_cnt] or _extract_ints(lines[1]) != [exp_tot]:
                return False, f"輸出不符，預期格數 {exp_cnt}、總價值 {exp_tot}。"
        return True, "稀疏棋盤子力總價值計算器通過！"

    def _chk_prac3(g):
        cell = _find_cell("10.8.3 練習", lambda c: "cnnc" in c["unparsed"] and "qry_sttn" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.8.3 練習題：公車轉乘路線鄰接表分析』。"
        cases = [
            ({"cnnc": [("Station_A", "Station_B"), ("Station_B", "Station_C"), ("Station_A", "Station_D")], "qry_sttn": "Station_B"}, ["Station_A", "Station_C"]),
            ({"cnnc": [("X", "Y"), ("Y", "Z")], "qry_sttn": "X"}, ["Y"]),
        ]
        for ov, exp_lst in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not any(_extract_literal_from_line(ln, list) == exp_lst for ln in lines):
                return False, f"相鄰站點不符，預期：{exp_lst!r}。"
        return True, "公車轉乘路線鄰接表分析通過！"

    def _chk_prac4(g):
        cell = _find_cell("10.8.4 練習", lambda c: "essy_wrds" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.8.4 練習題：英文單字出現頻率英雄榜』。"
        cases = [
            ({"essy_wrds": ["apple", "pie", "apple", "banana", "pie", "apple", "cat"]}, [("apple", 3), ("pie", 2), ("banana", 1), ("cat", 1)]),
            ({"essy_wrds": ["z", "a", "z", "b"]}, [("z", 2), ("a", 1), ("b", 1)]),
        ]
        for ov, exp_rows in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) != len(exp_rows):
                return False, f"輸出行數不符，預期 {len(exp_rows)} 行。"
            for ln, (wrd, cnt) in zip(lines, exp_rows):
                if wrd not in ln or _extract_ints(ln) != [cnt]:
                    return False, f"排序或次數不符，預期：{wrd} : {cnt}。"
        return True, "英文單字頻率英雄榜通過！"

    def _chk_prac5(g):
        cell = _find_cell("10.8.5 練習", lambda c: "ns108" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.8.5 練習題：首個重複整數與索引定位器』。"
        cases = [
            ({"ns108": [10, 20, 30, 40, 20, 50]}, [20, 4]),
            ({"ns108": [10, 20, 10, 30, 20]}, [10, 2]),
            ({"ns108": [1, 2, 3, 4, 5]}, "ALL_UNIQUE"),
        ]
        for ov, exp in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if isinstance(exp, str):
                if not lines or exp not in lines[-1]:
                    return False, "無重複時預期輸出 'ALL_UNIQUE'。"
            else:
                if not lines or _extract_ints(lines[-1]) != exp:
                    return False, f"重複數值與索引不符，預期：{exp[0]} / {exp[1]}。"
        return True, "首個重複整數與索引定位器通過！"

    def _chk_prac6(g):
        cell = _find_cell("10.8.6 練習", lambda c: "relations" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.8.6 練習題：APCS c291 小群體演算法完整實作』。"
        cases = [
            ({"relations": [1, 2, 0, 4, 3]}, 2),
            ({"relations": [2, 0, 1]}, 1),
            ({"relations": [0, 1, 2]}, 3),
        ]
        for ov, exp_cnt in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != [exp_cnt]:
                return False, f"小群體數量不符，預期：{exp_cnt}。"
        return True, "APCS c291 小群體演算法通過！"

    # --------------------------------------------------------------------------
    # 挑戰題（6 題共 25 分，全部固定變數覆寫沙盒對拍）
    # --------------------------------------------------------------------------
    def _chk_chal1(g):
        cell = _find_cell("10.8.1 挑戰", lambda c: "moves" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.8.1 挑戰題：首度自交點偵測』。"
        cases = [
            ({"moves": [(1, 0), (0, 1), (-1, 0), (0, -1), (1, 0)]}, (4, (0, 0))),
            ({"moves": [(1, 0), (1, 0), (0, 1)]}, "平安無事"),
        ]
        for ov, exp in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if isinstance(exp, str):
                if not lines or exp not in lines[-1]:
                    return False, "無自交時預期輸出 '平安無事'。"
            else:
                step_num, pt = exp
                if not lines or _extract_ints(lines[-1])[0] != step_num or _extract_literal_from_line(lines[-1], tuple) != pt:
                    return False, f"自交偵測不符，預期：第 {step_num} 步、座標 {pt!r}。"
        return True, "首度自交點偵測通過！"

    def _chk_chal2(g):
        cell = _find_cell("10.8.2 挑戰", lambda c: "mn_lctn" in c["unparsed"] and "tg108" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.8.2 挑戰題：稀疏踩地雷相鄰地雷計數』。"
        cases = [
            ({"mn_lctn": {(1, 1), (1, 2), (2, 2)}, "tg108": (1, 1)}, 1),
            ({"mn_lctn": {(0, 1), (1, 0), (2, 1), (1, 1)}, "tg108": (1, 1)}, 3),
        ]
        for ov, exp_cnt in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != [exp_cnt]:
                return False, f"相鄰四格地雷數不符，預期：{exp_cnt}。"
        return True, "稀疏踩地雷相鄰計數通過！"

    def _chk_chal3(g):
        cell = _find_cell("10.8.3 挑戰", lambda c: "graph" in c["unparsed"] and "user" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.8.3 挑戰題：尋找二度好友』。"
        cases = [
            ({"graph": {"A": ["B", "C"], "B": ["A", "D"], "C": ["A", "D", "E"], "D": ["B", "C"], "E": ["C"]}, "user": "A"}, ["D", "E"]),
            ({"graph": {"A": ["B"], "B": ["A", "C"], "C": ["B", "D"], "D": ["C"]}, "user": "C"}, ["A"]),
        ]
        for ov, exp_lst in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not any(_extract_literal_from_line(ln, list) == exp_lst for ln in lines):
                return False, f"二度好友不符，預期：{exp_lst!r}。"
        return True, "尋找二度好友挑戰通過！"

    def _chk_chal4(g):
        cell = _find_cell("10.8.4 挑戰", lambda c: "students" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.8.4 挑戰題：三欄位多準則複合排序』。"
        cases = [
            ({"students": {"Alice": (7, 90), "Bob": (8, 90), "Charlie": (7, 95), "David": (8, 85)}}, "Charlie"),
            ({"students": {"Zack": (7, 90), "Alice": (9, 90), "Bob": (8, 90)}}, "Zack"),
            ({"students": {"Zoe": (7, 90), "Aaron": (7, 90), "Ben": (7, 90)}}, "Aaron"),
        ]
        for ov, exp_name in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not lines or exp_name not in lines[-1]:
                return False, f"三欄位排序榜首不符，預期：{exp_name}。"
        return True, "三欄位多準則複合排序通過！"

    def _chk_chal5(g):
        cell = _find_cell("10.8.5 挑戰", lambda c: "stream" in c["unparsed"] and "k108" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.8.5 挑戰題：首個出現滿 K 次的元素判定』。"
        cases = [
            ({"stream": [2, 3, 5, 3, 2, 4, 3, 2], "k108": 3}, 3),
            ({"stream": [1, 2, 1, 2, 2], "k108": 2}, 1),
        ]
        for ov, exp in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != [exp]:
                return False, f"首個滿 K 次元素不符，預期：{exp}。"
        return True, "首個滿 K 次元素判定通過！"

    def _chk_chal6(g):
        cell = _find_cell("10.8.6 挑戰", lambda c: "particles" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.8.6 挑戰題：網格多物件移動碰撞消除模擬』。"
        cases = [
            ({"particles": [((0, 0), (1, 1)), ((2, 0), (-1, 1)), ((0, 2), (1, -1)), ((5, 5), (0, 0))]}, 1),
            ({"particles": [((0, 0), (0, 1)), ((0, 2), (0, -1)), ((3, 3), (0, 0)), ((4, 4), (1, 0))]}, 2),
        ]
        for ov, exp_cnt in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != [exp_cnt]:
                return False, f"未相撞存活粒子數不符，預期：{exp_cnt}。"
        return True, "網格多物件移動碰撞消除模擬通過！"

    test_cases = [
        ("10-8-1", "範例題", "機器人百萬地圖漫步偵測", 5, ["demo_v108"], _chk_ex1),
        ("10-8-1", "填空題", "起點座標元組加入集合", 5, ["vstd_pt"], _chk_fill1),
        ("10-8-1", "練習題", "探險家足跡覆蓋統計", 5, [], _chk_prac1),
        ("10-8-1", "挑戰題", "首度自交點偵測", 5, [], _chk_chal1),

        ("10-8-2", "範例題", "大地圖稀疏金幣收集器", 4, ["demo_cgld"], _chk_ex2),
        ("10-8-2", "填空題", "稀疏地圖放置與讀取旗幟", 4, ["res1", "res2"], _chk_fill2),
        ("10-8-2", "練習題", "稀疏棋盤子力總價值計算", 4, [], _chk_prac2),
        ("10-8-2", "挑戰題", "稀疏踩地雷相鄰計數", 4, [], _chk_chal2),

        ("10-8-3", "範例題", "社群好友網路圖建置", 4, ["demo_sgrph"], _chk_ex3),
        ("10-8-3", "填空題", "單向有向圖建置", 4, ["flgh_grph"], _chk_fill3),
        ("10-8-3", "練習題", "公車轉乘路線鄰接表分析", 4, [], _chk_prac3),
        ("10-8-3", "挑戰題", "尋找二度好友", 4, [], _chk_chal3),

        ("10-8-4", "範例題", "多準則排序英雄榜", 4, ["demo_spckd"], _chk_ex4),
        ("10-8-4", "填空題", "商品庫存量由大到小排序", 4, ["stck_tpls", "srt_stck"], _chk_fill4),
        ("10-8-4", "練習題", "英文單字頻率英雄榜", 4, [], _chk_prac4),
        ("10-8-4", "挑戰題", "三欄位多準則複合排序", 4, [], _chk_chal4),

        ("10-8-5", "範例題", "首個重複訪客瞬間鎖定", 4, ["demo_fdplc"], _chk_ex5),
        ("10-8-5", "填空題", "字串首個重複字母偵測", 4, ["fstrptchr"], _chk_fill5),
        ("10-8-5", "練習題", "首個重複整數與索引定位", 4, [], _chk_prac5),
        ("10-8-5", "挑戰題", "首個出現滿 K 次元素判定", 4, [], _chk_chal5),

        ("10-8-6", "範例題", "APCS g276 炸彈引爆原型", 4, ["demo_bombs", "demo_trgg"], _chk_ex6),
        ("10-8-6", "填空題", "APCS c291 朋友圈標記原型", 4, ["grp_cnt", "vstd8"], _chk_fill6),
        ("10-8-6", "練習題", "APCS c291 小群體完整實作", 4, [], _chk_prac6),
        ("10-8-6", "挑戰題", "網格多物件碰撞消除模擬", 4, [], _chk_chal6),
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
        badge = '🏆 完美滿分！你已經徹底攻克雜湊容器綜合實戰核心技術，具備 APCS 實戰高手水準！'
    elif total_score >= 80:
        badge = '🌟 優秀！觀念掌握非常扎實，稍微細心檢查即可登峰造極！'
    elif total_score >= 60:
        badge = '👍 及格！基本概念已建立，建議複習未通過的題目加強熟悉度！'
    else:
        badge = '💪 請再接再厲！建議回到上方微型階梯逐題操作並執行程式碼！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 10-8：雜湊容器綜合實戰：座標標記、稀疏網格與圖論前導 —— 自動評分報告")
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
        "unit": "10-8",
        "unit_title": "雜湊容器綜合實戰：座標標記、稀疏網格與圖論前導",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_10_8.py",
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
auto_grade_unit_10_8()

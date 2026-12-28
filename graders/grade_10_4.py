# ==============================================================================
# 🧪 《PythAPCS123》單元 10-4：字典常用方法與走訪技巧 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_10_4.py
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
NOTEBOOK_FILE = "PythAPCS123_10-4_dictionary_methods_and_traversal.ipynb"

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


def auto_grade_unit_10_4(env=None):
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
    # 單元 10-4 專用工具：逐格 AST 定位＋固定變數覆寫沙盒對拍（防硬印）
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
        return any(k in head for k in ("10.4.1", "10.4.2", "10.4.3", "10.4.4", "10.4.5", "10.4.6"))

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

    def _extract_floats(text):
        return [float(tok) for tok in re.findall(r"-?\d+(?:\.\d+)?", text)]

    def _extract_dict_from_line(ln):
        try:
            parsed_obj = ast.literal_eval(ln)
            if type(parsed_obj) is dict:
                return parsed_obj
        except Exception:
            pass
        if "{" in ln and "}" in ln:
            start_idx = ln.find("{")
            end_idx = ln.rfind("}")
            if start_idx < end_idx:
                try:
                    parsed_obj = ast.literal_eval(ln[start_idx : end_idx + 1])
                    if type(parsed_obj) is dict:
                        return parsed_obj
                except Exception:
                    pass
        return None

    # --------------------------------------------------------------------------
    # 範例題（6 題共 25 分）
    # --------------------------------------------------------------------------
    def _chk_ex1(g):
        if g.get("demo_alcsc") == 95 and g.get("demo_dvdsc") == 0 and g.get("demo_evasc") is None and g.get("demo_s104") == "未到考":
            return True, "已執行範例 10.4.1（get() 安全查詢）！"
        return False, "請執行上方『10.4.1 範例』儲存格。"

    def _chk_ex2(g):
        if (
            g.get("demo_vm104") == {"user_101": "Gold", "user_102": "Silver", "user_105": "Platinum"}
            and g.get("demo_qusr") == "user_102"
            and g.get("demo_ngst") == "user_999"
        ):
            return True, "已執行範例 10.4.2（in / not in 會員檢查）！"
        return False, "請執行上方『10.4.2 範例』儲存格。"

    def _chk_ex3(g):
        if g.get("demo_cntc") == {"Charlie": "0933-111", "Alice": "0912-345", "Bob": "0922-888"}:
            return True, "已執行範例 10.4.3（走訪通訊錄與鍵排序）！"
        return False, "請執行上方『10.4.3 範例』儲存格。"

    def _chk_ex4(g):
        avg = g.get("demo_a104")
        if (
            g.get("demo_t104") == 82500
            and g.get("demo_best") == 21000
            and g.get("demo_worst") == 12000
            and isinstance(avg, (int, float))
            and abs(avg - 16500.0) < 1e-6
        ):
            return True, "已執行範例 10.4.4（values() 統計與極值）！"
        return False, "請執行上方『10.4.4 範例』儲存格。"

    def _chk_ex5(g):
        if g.get("demo_slrs") == {"Alice": 50000, "Bob": 42000, "Charlie": 48000} and g.get("demo_new_pay") == 46200:
            return True, "已執行範例 10.4.5（items() 雙變數走訪）！"
        return False, "請執行上方『10.4.5 範例』儲存格。"

    def _chk_ex6(g):
        if (
            g.get("demo_dprcs") == {"Apple": 45, "Banana": 27, "Cherry": 108, "Durian": 180}
            and g.get("demo_lfrts") == {"Cherry": 120, "Durian": 200}
            and g.get("demo_sqdct") == {1: 1, 2: 4, 3: 9, 4: 16, 5: 25}
        ):
            return True, "已執行範例 10.4.6（字典生成式應用）！"
        return False, "請執行上方『10.4.6 範例』儲存格。"

    # --------------------------------------------------------------------------
    # 填空題（6 題共 25 分）
    # --------------------------------------------------------------------------
    def _chk_fill1(g):
        if g.get("prc104") != -1:
            return False, "請使用 menu.get(itm_nm104, -1) 取得預設價格 -1。"
        cell = _latest_cell(cells, lambda c: _match_tag(c, "10.4.1 填空"))
        if cell is not None and not _has_call(cell, "get"):
            return False, "請使用 .get() 方法查詢餐點價格。"
        return True, "成功使用 get() 查詢餐點價格！"

    def _chk_fill2(g):
        if g.get("status") != "未上架":
            return False, "請在 if item ___ invn104: 中填入 not in。"
        cell = _latest_cell(cells, lambda c: _match_tag(c, "10.4.2 填空"))
        if cell is not None and not _has_node(cell, ast.NotIn):
            return False, "請使用 not in 運算子判定不存在於字典。"
        return True, "成功使用 not in 判斷庫存狀態！"

    def _chk_fill3(g):
        if g.get("shrt_itms") != ["Pen", "Ruler"]:
            return False, "請補齊 for item in stck: 與 if stck[item] < 5:。"
        cell = _latest_cell(cells, lambda c: _match_tag(c, "10.4.3 填空"))
        if cell is not None and not _has_node(cell, ast.For):
            return False, "請使用 for 迴圈走訪 stck。"
        return True, "庫存不足商品清單篩選正確！"

    def _chk_fill4(g):
        avg = g.get("avg_sc104")
        if g.get("tot_sc7") != 344 or not isinstance(avg, (int, float)) or abs(avg - 86.0) > 1e-6:
            return False, "請補齊 sum(exm_sc.values()) 與 len(exm_sc)。"
        cell = _latest_cell(cells, lambda c: _match_tag(c, "10.4.4 填空"))
        if cell is not None and not (_has_call(cell, "values") and _has_call(cell, "sum") and _has_call(cell, "len")):
            return False, "請使用 sum(exm_sc.values()) 與 len(exm_sc)。"
        return True, "總分與平均分數計算正確！"

    def _chk_fill5(g):
        if g.get("affr_drnk") != ["Green Tea", "Oolong Tea"]:
            return False, "請補齊 drink_menu.items() 與 affr_drnk.append(drink)。"
        cell = _latest_cell(cells, lambda c: _match_tag(c, "10.4.5 填空"))
        if cell is not None and not (_has_call(cell, "items") and _has_call(cell, "append")):
            return False, "請使用 drink_menu.items() 與 affr_drnk.append(drink)。"
        return True, "雙變數解包篩選平價茶飲正確！"

    def _chk_fill6(g):
        if g.get("pssd_stu") != {"Peter": 85, "John": 72}:
            return False, "請補齊 raw_scores.items() 與門檻 60。"
        cell = _latest_cell(cells, lambda c: _match_tag(c, "10.4.6 填空"))
        if cell is not None and not (_has_node(cell, ast.DictComp) and _has_call(cell, "items")):
            return False, "請使用字典生成式搭配 raw_scores.items()。"
        return True, "字典生成式篩選及格學生正確！"

    # --------------------------------------------------------------------------
    # 練習題（6 題共 25 分，全部固定變數覆寫沙盒對拍，防硬印）
    # --------------------------------------------------------------------------
    def _chk_prac1(g):
        cell = _find_cell("10.4.1 練習", lambda c: "wrd_pt" in c["unparsed"] and "srch_wrds" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.4.1 練習題：單字積分查詢器』。"
        cases = [
            ({"wrd_pt": {"cat": 5, "dog": 8, "bird": 12}, "srch_wrds": ["dog", "fish", "cat"]}, 13),
            ({"wrd_pt": {"apple": 10, "banana": 15}, "srch_wrds": ["orange", "grape"]}, 0),
            ({"wrd_pt": {"a": 3, "b": 7}, "srch_wrds": ["a", "a", "b", "x", "a"]}, 16),
        ]
        for ov, exp in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != [exp]:
                return False, f"覆寫測資後總得分不符，預期：{exp}。"
        return True, "單字積分查詢器多組測資全數通過！"

    def _chk_prac2(g):
        cell = _find_cell("10.4.2 練習", lambda c: "blck" in c["unparsed"] and "vis_lgs" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.4.2 練習題：黑名單訪客即時過濾系統』。"
        cases = [
            (
                {"blck": {"192.168.1.10": "濫發請求", "10.0.0.5": "惡意爬蟲"}, "vis_lgs": ["192.168.1.10", "192.168.1.100", "10.0.0.5"]},
                [("封鎖", "192.168.1.10"), ("放行", "192.168.1.100"), ("封鎖", "10.0.0.5")],
            ),
            (
                {"blck": {"127.0.0.1": "本機測試"}, "vis_lgs": ["172.16.0.1", "127.0.0.1"]},
                [("放行", "172.16.0.1"), ("封鎖", "127.0.0.1")],
            ),
        ]
        for ov, exp in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) != len(exp):
                return False, f"輸出行數不符，預期 {len(exp)} 行。"
            for ln, (label, ip) in zip(lines, exp):
                if label not in ln or ip not in ln:
                    return False, f"過濾輸出不符，預期包含 '{label}' 與 '{ip}'。"
        return True, "黑名單訪客即時過濾系統通過！"

    def _chk_prac3(g):
        cell = _find_cell("10.4.3 練習", lambda c: "exm_outs" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.4.3 練習題：及格名單公告系統』。"
        cases = [
            (
                {"exm_outs": {"Tom": 75, "Ken": 52, "Amy": 90}},
                [("[合格]", "Tom", "75"), ("[需加強]", "Ken", "52"), ("[合格]", "Amy", "90")],
            ),
            (
                {"exm_outs": {"Leo": 60, "Zoe": 59}},
                [("[合格]", "Leo", "60"), ("[需加強]", "Zoe", "59")],
            ),
        ]
        for ov, exp in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) != len(exp):
                return False, f"輸出行數不符，預期 {len(exp)} 行。"
            for ln, (tag, stu, sc) in zip(lines, exp):
                if tag not in ln or stu not in ln or sc not in ln:
                    return False, f"公告格式不符，預期：{tag} {stu}: {sc}分。"
        return True, "及格名單公告系統通過！"

    def _chk_prac4(g):
        cell = _find_cell("10.4.4 練習", lambda c: "sensor_data" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.4.4 練習題：數據離群值計數』。"
        cases = [
            ({"sensor_data": {"Mon": 25.0, "Tue": 26.0, "Wed": 30.0, "Thu": 31.0, "Fri": 28.0}}, (28.0, 2)),
            ({"sensor_data": {"Sat": 20.0, "Sun": 20.0}}, (20.0, 0)),
            ({"sensor_data": {"D1": 10.0, "D2": 20.0, "D3": 30.0}}, (20.0, 1)),
        ]
        for ov, (exp_avg, exp_cnt) in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) < 2:
                return False, "請輸出兩行：平均溫度 與 高於平均天數。"
            fvals = _extract_floats(lines[0])
            ivals = _extract_ints(lines[1])
            if not fvals or abs(fvals[-1] - exp_avg) > 0.05:
                return False, f"平均溫度不符，預期：{exp_avg:.1f}。"
            if ivals != [exp_cnt]:
                return False, f"嚴格高於平均天數不符，預期：{exp_cnt}。"
        return True, "數據離群值計數多組測資通過！"

    def _chk_prac5(g):
        cell = _find_cell("10.4.5 練習", lambda c: "board104" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.4.5 練習題：最高分得主尋找』。"
        if not _has_call(cell, "items"):
            return False, "請使用 board104.items() 走訪玩家與分數。"
        cases = [
            ({"board104": {"player_A": 1500, "player_B": 2850, "player_C": 2100}}, ("player_B", 2850)),
            ({"board104": {"IronMan": 98, "Thor": 95, "Hulk": 92}}, ("IronMan", 98)),
            ({"board104": {"First": 50, "Second": 50, "Third": 10}}, ("First", 50)),
        ]
        for ov, (exp_name, exp_score) in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not lines or exp_name not in lines[-1] or _extract_ints(lines[-1]) != [exp_score]:
                return False, f"冠軍輸出不符，預期：{exp_name}（{exp_score} 分）。"
        return True, "最高分得主尋找（含同分保留首位）通過！"

    def _chk_prac6(g):
        cell = _find_cell("10.4.6 練習", lambda c: "wrds104" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.4.6 練習題：字串長度索引字典』。"
        if not _has_node(cell, ast.DictComp):
            return False, "請使用字典生成式 {w: len(w) for ...} 完成。"
        cases = [
            ({"wrds104": ["cat", "elephant", "dog", "tiger"]}, {"elephant": 8, "tiger": 5}),
            ({"wrds104": ["hi", "apcs", "python", "go"]}, {"apcs": 4, "python": 6}),
        ]
        for ov, exp_dct in cases:
            out, ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            matched = False
            for key_nm, obj in ns.items():
                if key_nm != "wrds104" and not key_nm.startswith("__") and type(obj) is dict and obj == exp_dct:
                    matched = True
                    break
            if not matched:
                for ln in _non_empty_lines(out):
                    parsed_obj = _extract_dict_from_line(ln)
                    if parsed_obj == exp_dct:
                        matched = True
                        break
            if not matched:
                return False, f"結果字典不符，預期：{exp_dct!r}。"
        return True, "字串長度索引字典生成式通過！"

    # --------------------------------------------------------------------------
    # 挑戰題（6 題共 25 分，全部固定變數覆寫沙盒對拍＋技法檢查）
    # --------------------------------------------------------------------------
    def _chk_chal1(g):
        cell = _find_cell("10.4.1 挑戰", lambda c: "tokens" in c["unparsed"] and "cnts" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.4.1 挑戰題：計數器累加實戰』。"
        if not _has_call(cell, "get"):
            return False, "請使用 cnts.get(ch, 0) + 1 累加。"
        if _has_node(cell, ast.If) or _has_node(cell, ast.IfExp):
            return False, "本題要求不使用 if-else，請純用 cnts.get(ch, 0) + 1 完成！"
        if "Counter" in cell["unparsed"]:
            return False, "本題禁止使用 collections.Counter！"
        cases = [
            ({"tokens": ["a", "b", "a", "c", "b", "a"]}, {"a": 3, "b": 2, "c": 1}),
            ({"tokens": ["x", "y", "x", "x", "z", "y"]}, {"x": 3, "y": 2, "z": 1}),
        ]
        for ov, exp_dct in cases:
            out, ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            if ns.get("cnts") != exp_dct:
                return False, f"統計結果 cnts 不符，預期：{exp_dct!r}。"
        return True, "get() 無 if-else 計數器挑戰通過！"

    def _chk_chal2(g):
        cell = _find_cell("10.4.2 挑戰", lambda c: "ns104" in c["unparsed"] and "tg104" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.4.2 挑戰題：兩數之和 Two Sum』。"
        if not _has_node(cell, ast.In):
            return False, "請使用 in 運算子搭配 seen 字典達成 O(N) 查詢。"
        cases = [
            ({"ns104": [2, 7, 11, 15], "tg104": 9}, [0, 1]),
            ({"ns104": [3, 2, 4, 8], "tg104": 6}, [1, 2]),
        ]
        for ov, exp_pair in cases:
            out, ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            seen_obj = ns.get("seen")
            if type(seen_obj) is not dict or not seen_obj:
                return False, "請將走訪過的數值與索引存入 seen 字典。"
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != exp_pair:
                return False, f"組合索引不符，預期：{tuple(exp_pair)}。"
        return True, "Two Sum 雜湊解法多組測資通過！"

    def _chk_chal3(g):
        cell = _find_cell("10.4.3 挑戰", lambda c: "cafe_menu" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.4.3 挑戰題：依字母順序格式化輸出菜單』。"
        if not _has_call(cell, "sorted"):
            return False, "請使用 sorted(cafe_menu.keys()) 依字母排序。"
        cases = [
            (
                {"cafe_menu": {"Mocha": 130, "Latte": 120, "Americano": 85, "Espresso": 75}},
                [(1, "Americano", 85), (2, "Espresso", 75), (3, "Latte", 120), (4, "Mocha", 130)],
            ),
            (
                {"cafe_menu": {"Tea": 40, "Cocoa": 90, "Juice": 60}},
                [(1, "Cocoa", 90), (2, "Juice", 60), (3, "Tea", 40)],
            ),
        ]
        for ov, exp_rows in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if len(lines) != len(exp_rows):
                return False, f"輸出行數不符，預期 {len(exp_rows)} 行。"
            for ln, (num, item_nm, price) in zip(lines, exp_rows):
                if not ln.startswith(f"{num}.") or item_nm not in ln or f"${price}" not in ln:
                    return False, f"格式不符，預期：{num}. {item_nm} : ${price}。"
        return True, "字母排序菜單格式化輸出通過！"

    def _chk_chal4(g):
        cell = _find_cell("10.4.4 挑戰", lambda c: "portfolio" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.4.4 挑戰題：極值差（全距 Range）計算』。"
        if _has_node(cell, ast.For) or _has_node(cell, ast.While):
            return False, "本題禁止手動迴圈比大小，請直接使用 max() 與 min() 搭配 values()！"
        if not (_has_call(cell, "max") and _has_call(cell, "min") and _has_call(cell, "values")):
            return False, "請使用 max(portfolio.values()) - min(portfolio.values())。"
        cases = [
            ({"portfolio": {"AAPL": 180, "TSLA": 240, "NVDA": 460, "MSFT": 330}}, 280),
            ({"portfolio": {"A": 50, "B": 125, "C": 90}}, 75),
        ]
        for ov, exp in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != [exp]:
                return False, f"價格全距不符，預期：{exp}。"
        return True, "極值全距計算挑戰通過！"

    def _chk_chal5(g):
        cell = _find_cell("10.4.5 挑戰", lambda c: "cd_cntr" in c["unparsed"] and "cntr_cd" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.4.5 挑戰題：反轉字典』。"
        if not _has_call(cell, "items"):
            return False, "請使用 cd_cntr.items() 走訪並反轉字典。"
        cases = [
            ({"cd_cntr": {"TW": "Taiwan", "JP": "Japan", "US": "USA"}}, {"Taiwan": "TW", "Japan": "JP", "USA": "US"}),
            ({"cd_cntr": {"KR": "Korea", "FR": "France"}}, {"Korea": "KR", "France": "FR"}),
        ]
        for ov, exp_dct in cases:
            out, ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            if ns.get("cntr_cd") != exp_dct:
                return False, f"反轉字典 cntr_cd 不符，預期：{exp_dct!r}。"
        return True, "反轉字典挑戰多組測資通過！"

    def _chk_chal6(g):
        cell = _find_cell("10.4.6 挑戰", lambda c: "mapping" in c["unparsed"])
        if cell is None:
            return False, "請完成並執行『10.4.6 挑戰題：單行字典反轉與大寫轉換』。"
        if not (_has_node(cell, ast.DictComp) and _has_call(cell, "upper")):
            return False, "請使用單行字典生成式並呼叫 .upper()。"
        cases = [
            ({"mapping": {"a": 1, "b": 2, "c": 3, "d": 4}}, {2: "B", 4: "D"}),
            ({"mapping": {"x": 6, "y": 7, "z": 8}}, {6: "X", 8: "Z"}),
        ]
        for ov, exp_dct in cases:
            out, ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            matched = False
            for key_nm, obj in ns.items():
                if key_nm != "mapping" and not key_nm.startswith("__") and type(obj) is dict and obj == exp_dct:
                    matched = True
                    break
            if not matched:
                for ln in _non_empty_lines(out):
                    parsed_obj = _extract_dict_from_line(ln)
                    if parsed_obj == exp_dct:
                        matched = True
                        break
            if not matched:
                return False, f"反轉大寫偶數篩選結果不符，預期：{exp_dct!r}。"
        return True, "單行字典反轉與大寫轉換挑戰通過！"

    test_cases = [
        ("10-4-1", "範例題", "安全查詢學生成績 get()", 5, ["demo_alcsc", "demo_dvdsc", "demo_evasc", "demo_s104"], _chk_ex1),
        ("10-4-1", "填空題", "使用 get() 查詢餐點價格", 5, ["prc104"], _chk_fill1),
        ("10-4-1", "練習題", "單字積分查詢器", 5, [], _chk_prac1),
        ("10-4-1", "挑戰題", "計數器累加實戰（無 if-else）", 5, [], _chk_chal1),

        ("10-4-2", "範例題", "會員權限檢查與 O(1) 判定", 4, ["demo_vm104", "demo_qusr", "demo_ngst"], _chk_ex2),
        ("10-4-2", "填空題", "快速庫存判定 not in", 4, ["status"], _chk_fill2),
        ("10-4-2", "練習題", "黑名單訪客即時過濾系統", 4, [], _chk_prac2),
        ("10-4-2", "挑戰題", "兩數之和 Two Sum 雜湊解法", 4, [], _chk_chal2),

        ("10-4-3", "範例題", "走訪通訊錄與依鍵排序", 4, ["demo_cntc"], _chk_ex3),
        ("10-4-3", "填空題", "走訪印出庫存不足商品", 4, ["shrt_itms"], _chk_fill3),
        ("10-4-3", "練習題", "及格名單公告系統", 4, [], _chk_prac3),
        ("10-4-3", "挑戰題", "依字母順序格式化輸出菜單", 4, [], _chk_chal3),

        ("10-4-4", "範例題", "月度銷售額極值與統計", 4, ["demo_t104", "demo_best", "demo_worst", "demo_a104"], _chk_ex4),
        ("10-4-4", "填空題", "計算平均考卷分數", 4, ["tot_sc7", "avg_sc104"], _chk_fill4),
        ("10-4-4", "練習題", "數據離群值計數", 4, [], _chk_prac4),
        ("10-4-4", "挑戰題", "極值差全距計算", 4, [], _chk_chal4),

        ("10-4-5", "範例題", "員工考績調整與雙變數走訪", 4, ["demo_slrs", "demo_new_pay"], _chk_ex5),
        ("10-4-5", "填空題", "雙變數解包列印菜單", 4, ["affr_drnk"], _chk_fill5),
        ("10-4-5", "練習題", "最高分得主尋找", 4, [], _chk_prac5),
        ("10-4-5", "挑戰題", "反轉字典（鍵值互換）", 4, [], _chk_chal5),

        ("10-4-6", "範例題", "字典生成式多樣應用", 4, ["demo_dprcs", "demo_lfrts", "demo_sqdct"], _chk_ex6),
        ("10-4-6", "填空題", "生成及格學生字典", 4, ["pssd_stu"], _chk_fill6),
        ("10-4-6", "練習題", "字串長度索引字典", 4, [], _chk_prac6),
        ("10-4-6", "挑戰題", "單行字典反轉與大寫轉換", 4, [], _chk_chal6),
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
        badge = '🏆 完美滿分！你已經徹底攻克字典核心技術，具備 APCS 實戰高手水準！'
    elif total_score >= 80:
        badge = '🌟 優秀！觀念掌握非常扎實，稍微細心檢查即可登峰造極！'
    elif total_score >= 60:
        badge = '👍 及格！基本概念已建立，建議複習未通過的題目加強熟悉度！'
    else:
        badge = '💪 請再接再厲！建議回到上方微型階梯逐題操作並執行程式碼！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 10-4：字典常用方法與走訪技巧 —— 自動評分報告")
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
    # 鐵律：絕不產生任何本地日誌暫存檔。
    # --------------------------------------------------------------------------
    log_data = {
        "unit": "10-4",
        "unit_title": "字典常用方法與走訪技巧",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_10_4.py",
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
auto_grade_unit_10_4()

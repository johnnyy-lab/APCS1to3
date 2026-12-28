# ==============================================================================
# 🧪 《PythAPCS123》單元 10-2：元組進階操作與可雜湊特性（Hashable） —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_10_2.py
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
NOTEBOOK_FILE = "PythAPCS123_10-2_tuple_advanced_and_hashable.ipynb"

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


def auto_grade_unit_10_2(env=None):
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
    # 單元 10-2 專用工具：逐格 AST 定位＋沙盒對拍＋固定變數覆寫對拍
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
        return any(k in head for k in ("範例 10.2.", "填空 10.2.", "練習 10.2.", "挑戰 10.2."))

    def _find_cell(tag, fallback_pred):
        found = _latest_cell(cells, lambda c: _match_tag(c, tag))
        if found is not None:
            return found
        return _latest_cell(cells, lambda c: not _is_tagged(c) and fallback_pred(c))

    def _has_io(cell):
        for node in ast.walk(cell["tree"]):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "input":
                return True
        return False

    def _has_call(cell, func_name):
        for node in ast.walk(cell["tree"]):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id == func_name:
                    return True
                if isinstance(node.func, ast.Attribute) and node.func.attr == func_name:
                    return True
        return False

    def _has_tuple_usage(cell):
        if _has_call(cell, "tuple"):
            return True
        return any(isinstance(node, ast.Tuple) for node in ast.walk(cell["tree"]))

    def _collect_assign_names(target):
        names = set()
        if isinstance(target, ast.Name):
            names.add(target.id)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for elt in target.elts:
                names.update(_collect_assign_names(elt))
        return names

    def _run_io_cell(cell, stdin_text):
        lines_in = stdin_text.splitlines()
        idx_box = [0]

        def _fake_input(_prompt=""):
            if idx_box[0] >= 200:
                raise EOFError("input limit")
            if idx_box[0] >= len(lines_in):
                raise EOFError("EOF")
            line_out = lines_in[idx_box[0]]
            idx_box[0] += 1
            return line_out

        buf = io.StringIO()
        old_stdin = sys.stdin
        ns = {"input": _fake_input}
        try:
            sys.stdin = io.StringIO(stdin_text)
            with contextlib.redirect_stdout(buf):
                exec(compile(cell["tree"], "<student>", "exec"), ns, ns)
        except StopIteration:
            return None, "輸入次數超過預期"
        except Exception as exc:
            return None, f"{type(exc).__name__}: {exc}"
        finally:
            sys.stdin = old_stdin
        return buf.getvalue().replace("\r\n", "\n"), None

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

    def _norm_spaces(text):
        return " ".join(text.strip().split())

    def _run_cases(cell, cases, checker_fn, empty_msg):
        if cell is None:
            return False, empty_msg
        if not _has_io(cell):
            return False, "本題需使用 input() 讀取測試資料，不可硬寫固定答案！"
        for stdin_text, expected in cases:
            out, err = _run_io_cell(cell, stdin_text)
            if err is not None:
                return False, f"測資執行失敗（{err}）。"
            ok_case, fail_msg = checker_fn(out, expected)
            if not ok_case:
                return False, fail_msg
        return True, "多組測資對拍全數通過！"

    # --------------------------------------------------------------------------
    # 範例題（6 題共 25 分）
    # --------------------------------------------------------------------------
    def _chk_ex1(g):
        if g.get("demo_lst") == [99, 20, 30] and g.get("demo_t0") == (10, 20, 30) and g.get("demo_hybr") == ([1, 2, 3], "Fixed"):
            return True, "已執行範例 10.2.1（id() 觀察可變與不可變）！"
        return False, "請執行上方『範例 10.2.1』儲存格。"

    def _chk_ex2(g):
        if g.get("demo_nhsh") == hash(42) and g.get("demo_shsh") == hash("APCS") and g.get("demo_thsh") == hash((3, 5)):
            return True, "已執行範例 10.2.2（hash() 可雜湊特性）！"
        return False, "請執行上方『範例 10.2.2』儲存格。"

    def _chk_ex3(g):
        if g.get("demo_node") == (1, (2, 4), "Checkpoint_A") and g.get("demo_node_id") == 1 and g.get("demo_node_name") == "Checkpoint_A":
            return True, "已執行範例 10.2.3（巢狀元組與多層解包）！"
        return False, "請執行上方『範例 10.2.3』儲存格。"

    def _chk_ex4(g):
        if g.get("demo_DRCT") == [(-1, 0), (1, 0), (0, -1), (0, 1)] and g.get("demo_spos") == (2, 2):
            return True, "已執行範例 10.2.4（方向向量元組探測）！"
        return False, "請執行上方『範例 10.2.4』儲存格。"

    def _chk_ex5(g):
        if type(g.get("demo_srprt")) is tuple and g.get("demo_srprt") == (96, 78, 439, 87):
            return True, "已執行範例 10.2.5（多值統計打包與解包）！"
        return False, "請執行上方『範例 10.2.5』儲存格。"

    def _chk_ex6(g):
        rk = g.get("demo_rnkd")
        if type(rk) is list and len(rk) == 4 and [item[1] for item in rk] == ["Bob", "Charlie", "Alice", "David"]:
            return True, "已執行範例 10.2.6（元組多條件排序）！"
        return False, "請執行上方『範例 10.2.6』儲存格。"

    # --------------------------------------------------------------------------
    # 填空題（6 題共 25 分，支援有／無 _ih）
    # --------------------------------------------------------------------------
    def _chk_fill1(g):
        oa = g.get("orgn_addr")
        na = g.get("new_addr")
        if type(oa) is not int or type(na) is not int or oa == na or g.get("sm_objc") is not False:
            return False, "請使用 id(base_t) 取得前後位址，確認 orgn_addr != new_addr 且 sm_objc is False。"
        cell = _latest_cell(cells, lambda c: _match_tag(c, "填空 10.2.1"))
        if cell is not None:
            id_calls = sum(
                1 for n in ast.walk(cell["tree"])
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "id"
            )
            if id_calls < 2:
                return False, "請分別對重新賦值前後呼叫兩次 id(base_t)。"
        return True, "成功使用 id() 驗證元組記憶體位址變化！"

    def _chk_fill2(g):
        if g.get("coord") != (10, 20) or g.get("h_val") != hash((10, 20)):
            return False, "請在 ___ 填入 hash，計算 coord 的雜湊指紋。"
        cell = _latest_cell(cells, lambda c: _match_tag(c, "填空 10.2.2"))
        if cell is not None and not _has_call(cell, "hash"):
            return False, "請使用 hash(coord) 計算雜湊值。"
        return True, "成功計算元組 (10, 20) 的雜湊指紋！"

    def _chk_fill3(g):
        if g.get("sid") != 101 or g.get("name") != "David" or g.get("math") != 95:
            return False, "請在巢狀解包 ___ 填入 math，取出數學成績 95。"
        cell = _latest_cell(cells, lambda c: _match_tag(c, "填空 10.2.3"))
        if cell is not None:
            has_nested = any(
                isinstance(st, ast.Assign)
                and any(
                    isinstance(t, ast.Tuple) and any(isinstance(e, ast.Tuple) for e in t.elts)
                    for t in st.targets
                )
                for st in ast.walk(cell["tree"])
            )
            if not has_nested:
                return False, "請使用巢狀元組解包 sid, name, (chi, eng, math) = rcrd102。"
        return True, "多層巢狀解包完全正確！"

    def _chk_fill4(g):
        dr = g.get("DRCT_8")
        expected = {(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)}
        if type(dr) is not list or len(dr) != 8 or dr[-1] != (1, 1) or set(dr) != expected:
            return False, "請將最後一個對角向量補為 (1, 1)，使 DRCT_8 完整包含八方向。"
        return True, "八方向向量清單補齊正確！"

    def _chk_fill5(g):
        st = g.get("sums_tuple")
        if g.get("odd_sum102") != 25 or g.get("evn_sum102") != 30 or type(st) is not tuple or st != (25, 30):
            return False, "請將奇數和與偶數和打包為 sums_tuple = (odd_sum102, evn_sum102)。"
        return True, "奇偶總和雙值元組打包正確！"

    def _chk_fill6(g):
        if g.get("key1") != (-90, 2) or g.get("key2") != (-90, 1) or g.get("p2_bttr") is not True:
            return False, "請在 key2 = (-p2_score, ___) 填入 p2_penalties。"
        cell = _latest_cell(cells, lambda c: _match_tag(c, "填空 10.2.6"))
        if cell is not None and "p2_penalties" not in cell["unparsed"]:
            return False, "請使用變數 p2_penalties 建構 key2。"
        return True, "雙條件排序鍵值建構正確！"

    # --------------------------------------------------------------------------
    # 練習題（6 題共 25 分，全部 input() 沙盒多組對拍）
    # --------------------------------------------------------------------------
    def _chk_prac1(g):
        cell = _find_cell("練習 10.2.1", lambda c: _has_io(c) and _has_call(c, "id"))
        if cell is None:
            return False, "請完成並執行『練習 10.2.1：不可變字串與元組位址驗證儀』。"
        if not (_has_call(cell, "id") and _has_tuple_usage(cell)):
            return False, "請使用元組與 id() 比較位址變化。"
        cases = [("5\n", ([5, 10], "DIFFERENT")), ("100\n", ([100, 200], "DIFFERENT")), ("-3\n", ([-3, -6], "DIFFERENT"))]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if len(lines) < 2:
                return False, "請輸出兩行：第一行為 t2 元素，第二行為 SAME 或 DIFFERENT。"
            if _extract_ints(lines[0]) != exp[0] or lines[1].upper() != exp[1]:
                return False, f"輸出不符，預期：{exp[0]} / {exp[1]}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『練習 10.2.1』。")

    def _chk_prac2(g):
        cell = _find_cell(
            "練習 10.2.2",
            lambda c: _has_io(c) and _has_call(c, "hash") and ("EQUAL" in c["unparsed"]),
        )
        if cell is None:
            return False, "請完成並執行『練習 10.2.2：元組雜湊一致性驗證』。"
        if not _has_call(cell, "hash"):
            return False, "請使用 hash() 計算兩元組的雜湊值。"
        cases = [("7 9\n", "EQUAL"), ("-3 100\n", "EQUAL")]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if len(lines) < 2:
                return False, "請輸出兩行：第一行 EQUAL，第二行 HASHABLE OK（或安全作為字典提示）。"
            if lines[0].upper() != exp:
                return False, "第一行請輸出 EQUAL。"
            ln2 = lines[1]
            if ln2.upper() != "HASHABLE OK" and "安全作為字典" not in ln2:
                return False, "第二行請輸出 'HASHABLE OK' 或包含 '安全作為字典' 的提示。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『練習 10.2.2』。")

    def _chk_prac3(g):
        cell = _find_cell("練習 10.2.3", lambda c: _has_io(c) and _has_tuple_usage(c) and ("// 3" in c["unparsed"]))
        if cell is None:
            return False, "請完成並執行『練習 10.2.3：學生卡成績統計器』。"
        cases = [
            ("101 Amy 80 90 100\n", ("101 Amy", [270, 90])),
            ("205 Ken 70 75 80\n", ("205 Ken", [225, 75])),
            ("309 Eva 60 61 61\n", ("309 Eva", [182, 60])),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if len(lines) < 2:
                return False, "請輸出兩行：學號姓名 與 總分平均。"
            if _norm_spaces(lines[0]) != exp[0] or _extract_ints(lines[1]) != exp[1]:
                return False, f"輸出不符，預期：{exp[0]} / {exp[1]}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『練習 10.2.3』。")

    def _chk_prac4(g):
        cell = _find_cell("練習 10.2.4", lambda c: _has_io(c) and ("OUT OF BOUNDS" in c["unparsed"]))
        if cell is None:
            return False, "請完成並執行『練習 10.2.4：網格安全位移探測器』。"
        cases = [
            ("4 4\n0 1 0\n", "OUT OF BOUNDS"),
            ("4 4\n1 1 3\n", "VALID 1 2"),
            ("4 4\n1 1 1\n", "VALID 2 1"),
            ("4 4\n0 0 2\n", "OUT OF BOUNDS"),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines or _norm_spaces(lines[-1]) != exp:
                return False, f"位移判定不符，預期：{exp}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『練習 10.2.4』。")

    def _chk_prac5(g):
        cell = _find_cell(
            "練習 10.2.5",
            lambda c: _has_io(c) and _has_tuple_usage(c) and _has_call(c, "max") and _has_call(c, "min") and _has_call(c, "sum"),
        )
        if cell is None:
            return False, "請完成並執行『練習 10.2.5：四合一數據分析打包器』。"
        cases = [
            ("10 20 30 40\n", [4, 40, 10, 100]),
            ("5 5 5\n", [3, 5, 5, 15]),
            ("-5 0 12 -2\n", [4, 12, -5, 5]),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != exp:
                return False, f"統計結果不符，預期：{' '.join(str(k) for k in exp)}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『練習 10.2.5』。")

    def _chk_prac6(g):
        cell = _find_cell("練習 10.2.6", lambda c: _has_io(c) and _has_tuple_usage(c) and ("<" in c["unparsed"]) and ("for " not in c["unparsed"]))
        if cell is None:
            return False, "請完成並執行『練習 10.2.6：兩位選手多條件勝負判定』。"
        cases = [
            ("4 120 1\n5 300 2\n", [2]),
            ("4 150 10\n4 120 20\n", [20]),
            ("4 100 20\n4 150 10\n", [20]),
            ("4 120 15\n4 120 8\n", [8]),
            ("4 120 3\n4 120 9\n", [3]),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != exp:
                return False, f"勝者 ID 不符，預期：{exp[0]}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『練習 10.2.6』。")

    # --------------------------------------------------------------------------
    # 挑戰題（6 題共 25 分）
    # --------------------------------------------------------------------------
    def _chk_chal1(g):
        cell = _find_cell("挑戰 10.2.1", lambda c: ("MUTABLE DETECTED" in c["unparsed"]) and ("SAFE" in c["unparsed"]))
        if cell is None:
            return False, "請完成並執行『挑戰 10.2.1：純淨元組檢測器』。"
        cases = [
            ({"test_items": [10, "Hello", (1, 2), 3.14]}, "SAFE"),
            ({"test_items": [10, [1, 2], "Hello"]}, "MUTABLE DETECTED"),
        ]
        for ov, exp in cases:
            out, _ns, err = _run_with_overrides(cell, ov)
            if err is not None:
                return False, f"執行失敗（{err}）。"
            lines = _non_empty_lines(out)
            if not lines or _norm_spaces(lines[-1]).upper() != exp:
                return False, f"當 test_items={ov['test_items']!r} 時，預期輸出 '{exp}'。"
        return True, "純淨元組檢測器正反測資全數通過！"

    def _chk_chal2(g):
        cell = _find_cell("挑戰 10.2.2", lambda c: _has_io(c) and ("PASSED" in c["unparsed"]) and _has_call(c, "hash"))
        if cell is None:
            return False, "請完成並執行『挑戰 10.2.2：動態資料不可變性守護檢測』。"
        if not (_has_call(cell, "tuple") and _has_call(cell, "hash")):
            return False, "請使用 tuple() 封裝並呼叫 hash() 驗證。"
        cases = [("1 2 3 4\n", "PASSED"), ("-10 0 25\n", "PASSED")]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines or lines[-1].upper() != exp:
                return False, "雜湊驗證成功應輸出 'PASSED'。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『挑戰 10.2.2』。")

    def _chk_chal3(g):
        cell = _find_cell(
            "挑戰 10.2.3",
            lambda c: _has_io(c)
            and _has_call(c, "abs")
            and _has_tuple_usage(c)
            and not _has_call(c, "sort")
            and not _has_call(c, "sorted")
            and not _has_call(c, "min"),
        )
        if cell is None:
            return False, "請完成並執行『挑戰 10.2.3：二維多線段長度統計』。"
        cases = [
            ("0 0 3 4\n1 1 2 5\n", [12]),
            ("-2 3 2 -1\n5 5 5 5\n", [8]),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != exp:
                return False, f"兩線段長度總和不符，預期：{exp[0]}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『挑戰 10.2.3』。")

    def _chk_chal4(g):
        cell = _find_cell("挑戰 10.2.4", lambda c: _has_io(c) and _has_tuple_usage(c) and ("(-1, 0)" in c["unparsed"]))
        if cell is None:
            return False, "請完成並執行『挑戰 10.2.4：連續向量步進路徑生成』。"
        cases = [
            ("2 2\n3\n0\n3\n1\n", [[2, 2], [1, 2], [1, 3], [2, 3]]),
            ("0 0\n2\n2\n1\n", [[0, 0], [0, -1], [1, -1]]),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if len(lines) != len(exp):
                return False, f"應逐行輸出 {len(exp)} 個座標（含起點）。"
            for ln, pt in zip(lines, exp):
                if _extract_ints(ln) != pt:
                    return False, f"路徑座標不符，預期：{tuple(pt)}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『挑戰 10.2.4』。")

    def _chk_chal5(g):
        cell = _find_cell("挑戰 10.2.5", lambda c: _has_io(c) and _has_tuple_usage(c) and ("< 0" in c["unparsed"]) and ("> 0" in c["unparsed"]))
        if cell is None:
            return False, "請完成並執行『挑戰 10.2.5：正負數與零計數三元組』。"
        if not _has_tuple_usage(cell):
            return False, "請將三個計數打包為元組 (pos_cnt, neg_cnt, zero_cnt)。"
        cases = [
            ("1 -2 0 3 -4 0 5\n", [3, 2, 2]),
            ("0 0 0\n", [0, 0, 3]),
            ("-1 -2 -3\n", [0, 3, 0]),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != exp:
                return False, f"計數三元組不符，預期：{tuple(exp)}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『挑戰 10.2.5』。")

    def _chk_chal6(g):
        cell = _find_cell(
            "挑戰 10.2.6",
            lambda c: _has_io(c)
            and _has_call(c, "abs")
            and (_has_call(c, "sort") or _has_call(c, "sorted") or _has_call(c, "min")),
        )
        if cell is None:
            return False, "請完成並執行『挑戰 10.2.6：三點距離原點多準則排序』。"
        cases = [
            ("3 4\n1 1\n2 0\n", [1, 1]),
            ("1 2\n-2 1\n2 -1\n", [-2, 1]),
            ("1 3\n1 -3\n2 2\n", [1, -3]),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != exp:
                return False, f"第一名座標不符，預期：{exp[0]} {exp[1]}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『挑戰 10.2.6』。")

    test_cases = [
        ("10-2-1", "範例題", "觀察可變串列與不可變元組 id", 5, ["demo_lst", "demo_t0", "demo_hybr"], _chk_ex1),
        ("10-2-1", "填空題", "使用 id() 驗證位址變化", 5, ["orgn_addr", "new_addr", "sm_objc"], _chk_fill1),
        ("10-2-1", "練習題", "不可變字串與元組位址驗證儀", 5, [], _chk_prac1),
        ("10-2-1", "挑戰題", "純淨元組檢測器", 5, [], _chk_chal1),

        ("10-2-2", "範例題", "hash() 可雜湊與報錯捕捉", 4, ["demo_nhsh", "demo_shsh", "demo_thsh"], _chk_ex2),
        ("10-2-2", "填空題", "檢查候選資料雜湊能力", 4, ["coord", "h_val"], _chk_fill2),
        ("10-2-2", "練習題", "元組雜湊一致性驗證", 4, [], _chk_prac2),
        ("10-2-2", "挑戰題", "動態資料不可變性守護檢測", 4, [], _chk_chal2),

        ("10-2-3", "範例題", "巢狀元組結構與多層解包", 4, ["demo_node", "demo_node_id", "demo_node_name"], _chk_ex3),
        ("10-2-3", "填空題", "多層巢狀解包提取數學成績", 4, ["sid", "name", "math"], _chk_fill3),
        ("10-2-3", "練習題", "學生卡成績統計器", 4, [], _chk_prac3),
        ("10-2-3", "挑戰題", "二維多線段長度統計", 4, [], _chk_chal3),

        ("10-2-4", "範例題", "方向向量元組與相鄰探測", 4, ["demo_DRCT", "demo_spos"], _chk_ex4),
        ("10-2-4", "填空題", "補齊八方向對角線向量", 4, ["DRCT_8"], _chk_fill4),
        ("10-2-4", "練習題", "網格安全位移探測器", 4, [], _chk_prac4),
        ("10-2-4", "挑戰題", "連續向量步進路徑生成", 4, [], _chk_chal4),

        ("10-2-5", "範例題", "多值統計打包與解包接收", 4, ["demo_srprt"], _chk_ex5),
        ("10-2-5", "填空題", "奇偶總和打包雙值元組", 4, ["odd_sum102", "evn_sum102", "sums_tuple"], _chk_fill5),
        ("10-2-5", "練習題", "四合一數據分析打包器", 4, [], _chk_prac5),
        ("10-2-5", "挑戰題", "正負數與零計數三元組", 4, [], _chk_chal5),

        ("10-2-6", "範例題", "元組比大小與多條件排序", 4, ["demo_rnkd"], _chk_ex6),
        ("10-2-6", "填空題", "建構雙條件元組比較大小", 4, ["key1", "key2", "p2_bttr"], _chk_fill6),
        ("10-2-6", "練習題", "兩位選手多條件勝負判定", 4, [], _chk_prac6),
        ("10-2-6", "挑戰題", "三點距離原點多準則排序", 4, [], _chk_chal6),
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
        badge = '🏆 完美滿分！你已經徹底攻克元組核心技術，具備 APCS 實戰高手水準！'
    elif total_score >= 80:
        badge = '🌟 優秀！觀念掌握非常扎實，稍微細心檢查即可登峰造極！'
    elif total_score >= 60:
        badge = '👍 及格！基本概念已建立，建議複習未通過的題目加強熟悉度！'
    else:
        badge = '💪 請再接再厲！建議回到上方微型階梯逐題操作並執行程式碼！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 10-2：元組進階操作與可雜湊特性（Hashable） —— 自動評分報告")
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
        "unit": "10-2",
        "unit_title": "元組進階操作與可雜湊特性（Hashable）",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_10_2.py",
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
auto_grade_unit_10_2()

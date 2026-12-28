# ==============================================================================
# 🧪 《PythAPCS123》單元 10-1：元組特性、建立與不可變保護機制 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_10_1.py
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
NOTEBOOK_FILE = "PythAPCS123_10-1_tuple_creation_and_immutability.ipynb"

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


def auto_grade_unit_10_1(env=None):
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
    # 單元 10-1 專用工具：逐格 AST 定位＋隔離 stdin/stdout 沙盒對拍
    # --------------------------------------------------------------------------
    import io
    import re
    import contextlib

    cells = _parsed_cells(env)

    def _first_line(cell):
        lines = cell["src"].strip().splitlines()
        return lines[0] if lines else ""

    def _match_tag(cell, keyword):
        return keyword in _first_line(cell)

    def _is_tagged(cell):
        head = _first_line(cell)
        return any(k in head for k in ("範例 10.1.", "填空 10.1.", "練習 10.1.", "挑戰 10.1."))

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

    def _has_slice(cell):
        return any(isinstance(node, ast.Slice) for node in ast.walk(cell["tree"]))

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
        if g.get("demo_mylst") == [999, 20, 30] and type(g.get("demo_mytpl")) is tuple and g.get("demo_mytpl") == (10, 20, 30):
            return True, "已執行範例 10.1.1（串列可變 vs 元組不可變）！"
        return False, "請執行上方『範例 10.1.1』儲存格。"

    def _chk_ex2(g):
        if (
            g.get("demo_tempt") == ()
            and type(g.get("demo_tempt")) is tuple
            and type(g.get("demo_ntpl")) is int
            and g.get("demo_ntpl") == 100
            and type(g.get("demo_rltpl")) is tuple
            and g.get("demo_rltpl") == (100,)
        ):
            return True, "已執行範例 10.1.2（單元素元組逗號陷阱）！"
        return False, "請執行上方『範例 10.1.2』儲存格。"

    def _chk_ex3(g):
        if g.get("demo_wkdy") == ("Mon", "Tue", "Wed", "Thu", "Fri") and g.get("demo_rdys") == ("Sun", "Sat", "Fri", "Thu", "Wed", "Tue", "Mon"):
            return True, "已執行範例 10.1.3（元組索引與切片）！"
        return False, "請執行上方『範例 10.1.3』儲存格。"

    def _chk_ex4(g):
        if type(g.get("demo_nt101")) is tuple and g.get("demo_nt101") == (99, 20, 30, 40):
            return True, "已執行範例 10.1.4（元組與串列雙向互轉）！"
        return False, "請執行上方『範例 10.1.4』儲存格。"

    def _chk_ex5(g):
        if (
            g.get("demo_uinf") == ("Bob", 17, "Taipei")
            and g.get("demo_name") == "Bob"
            and g.get("demo_s101") == [("Alice", 95), ("Charlie", 88), ("David", 92)]
        ):
            return True, "已執行範例 10.1.5（元組解包賦值）！"
        return False, "請執行上方『範例 10.1.5』儲存格。"

    def _chk_ex6(g):
        gd = g.get("demo_gd101")
        expected_gd = [
            [".", "*", ".", ".", "."],
            [".", ".", ".", ".", "."],
            [".", ".", ".", "*", "."],
            ["*", ".", ".", ".", "."],
        ]
        if gd == expected_gd:
            return True, "已執行範例 10.1.6（二維座標元組封裝）！"
        return False, "請執行上方『範例 10.1.6』儲存格。"

    # --------------------------------------------------------------------------
    # 填空題（6 題共 25 分，支援有／無 _ih）
    # --------------------------------------------------------------------------
    def _chk_fill1(g):
        if g.get("port") != 8080 or g.get("stts101") != "ONLINE":
            return False, "請確認 port 為 srv_cnfg[0]（8080）、stts101 為 srv_cnfg[-1] 或 srv_cnfg[2]（'ONLINE'）。"
        cell = _latest_cell(cells, lambda c: _match_tag(c, "填空 10.1.1"))
        if cell is not None:
            subscripts = [
                n for n in ast.walk(cell["tree"])
                if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id == "srv_cnfg"
            ]
            if len(subscripts) < 2:
                return False, "請使用 srv_cnfg[索引] 安全讀取兩個欄位。"
        return True, "成功讀取通訊埠 8080 與狀態 'ONLINE'！"

    def _chk_fill2(g):
        st = g.get("single_t")
        if g.get("num_val101") != 88 or type(st) is not tuple or st != (88,):
            return False, "請將 ___ 補為 101, 讓 single_t 成為單元素元組 (num_val101,)！"
        cell = _latest_cell(cells, lambda c: _match_tag(c, "填空 10.1.2"))
        if cell is not None:
            has_tpl = any(
                isinstance(n, ast.Tuple)
                and len(n.elts) == 1
                and isinstance(n.elts[0], ast.Name)
                and n.elts[0].id == "num_val101"
                for n in ast.walk(cell["tree"])
            )
            if not has_tpl:
                return False, "請確認 single_t = (num_val101,) 使用了 num_val101 變數與逗號。"
        return True, "成功修復單元素元組 single_t = (88,)！"

    def _chk_fill3(g):
        wk = g.get("weekend")
        wr = g.get("wkdy_rev")
        if type(wk) is not tuple or wk != ("六", "日") or type(wr) is not tuple or wr != ("五", "四", "三", "二", "一"):
            return False, "請確認 weekend == ('六', '日') 且 wkdy_rev == ('五', '四', '三', '二', '一')。"
        cell = _latest_cell(cells, lambda c: _match_tag(c, "填空 10.1.3"))
        if cell is not None and not _has_slice(cell):
            return False, "請使用元組切片表達式完成 weekend 與 wkdy_rev。"
        return True, "切片提取週末與平日反轉完全正確！"

    def _chk_fill4(g):
        wl = g.get("work_list")
        st = g.get("sorted_t")
        if type(wl) is not list or wl != [10, 20, 30, 40, 50] or type(st) is not tuple or st != (10, 20, 30, 40, 50):
            return False, "請使用 list(raw_t) 轉串列排序後，再用 tuple(work_list) 封裝回元組。"
        cell = _latest_cell(cells, lambda c: _match_tag(c, "填空 10.1.4"))
        if cell is not None and not (_has_call(cell, "list") and _has_call(cell, "tuple")):
            return False, "請確認同時使用 list(...) 與 tuple(...) 進行轉型。"
        return True, "元組轉串列排序再封裝完全正確！"

    def _chk_fill5(g):
        if g.get("px") != 3 or g.get("py") != 7 or g.get("pz") != 12 or g.get("manh_dst") != 22:
            return False, "請在 px, ___, pz = coord_3d 中填入 py，使曼哈頓距離為 22。"
        cell = _latest_cell(cells, lambda c: _match_tag(c, "填空 10.1.5"))
        if cell is not None:
            has_unpack = any(
                isinstance(st, ast.Assign)
                and any(isinstance(t, ast.Tuple) and len(t.elts) == 3 for t in st.targets)
                for st in ast.walk(cell["tree"])
            )
            if not has_unpack:
                return False, "請使用三維元組解包 px, py, pz = coord_3d。"
        return True, "三維座標解包與距離計算正確！"

    def _chk_fill6(g):
        if g.get("insd_cnt") != 2:
            return False, "請在 for r, ___ in pt: 中填入 c，統計嚴格位於內部的點數（應為 2）。"
        cell = _latest_cell(cells, lambda c: _match_tag(c, "填空 10.1.6"))
        if cell is not None:
            has_for_unpack = any(
                isinstance(n, ast.For) and isinstance(n.target, ast.Tuple) and len(n.target.elts) == 2
                for n in ast.walk(cell["tree"])
            )
            if not has_for_unpack:
                return False, "請使用 for r, c in pt: 解包座標元組。"
        return True, "網格內部座標統計正確（2 個）！"

    # --------------------------------------------------------------------------
    # 練習題（6 題共 25 分，全部 input() 沙盒多組對拍）
    # --------------------------------------------------------------------------
    def _chk_prac1(g):
        cell = _find_cell(
            "練習 10.1.1",
            lambda c: _has_io(c)
            and _has_tuple_usage(c)
            and any(isinstance(n, ast.Mult) for n in ast.walk(c["tree"]))
            and not _match_tag(c, "挑戰"),
        )
        if cell is None:
            return False, "請完成並執行『練習 10.1.1：不可變常數守護者』。"
        if not _has_tuple_usage(cell):
            return False, "請將三個整數打包為元組後再進行運算。"
        cases = [
            ("3 5 7\n2\n", ("3 5 7", "6 10 14")),
            ("10 20 30\n0\n", ("10 20 30", "0 0 0")),
            ("-2 4 5\n-3\n", ("-2 4 5", "6 -12 -15")),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if len(lines) < 2:
                return False, "請輸出兩行：第一行為原始數值，第二行為乘上倍率後的結果。"
            if _extract_ints(lines[0]) != _extract_ints(exp[0]) or _extract_ints(lines[1]) != _extract_ints(exp[1]):
                return False, f"輸出不符，預期兩行：{exp[0]} / {exp[1]}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『練習 10.1.1』。")

    def _chk_prac2(g):
        cell = _find_cell(
            "練習 10.1.2",
            lambda c: _has_io(c) and _has_tuple_usage(c) and ("TUPLE" in c["unparsed"]) and ("INT" in c["unparsed"]),
        )
        if cell is None:
            return False, "請完成並執行『練習 10.1.2：元組型態與長度量測儀』。"
        if not (_has_call(cell, "type") or _has_call(cell, "isinstance")):
            return False, "請使用 type() 或 isinstance() 判斷物件型態。"
        cases = [("42\n", ["INT", "TUPLE 1"]), ("0\n", ["INT", "TUPLE 1"])]

        def _cmp(out, exp):
            lines = [_norm_spaces(ln) for ln in _non_empty_lines(out)]
            if lines != exp:
                return False, "請依序輸出兩行：'INT' 與 'TUPLE 1'。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『練習 10.1.2』。")

    def _chk_prac3(g):
        cell = _find_cell(
            "練習 10.1.3",
            lambda c: _has_io(c) and (_has_slice(c) or _has_call(c, "reversed")) and ("YES" not in c["unparsed"]),
        )
        if cell is None:
            return False, "請完成並執行『練習 10.1.3：數列頭尾裁切與中間反轉器』。"
        if not (_has_slice(cell) or _has_call(cell, "reversed")):
            return False, "請使用切片或 reversed() 完成去頭尾反轉。"
        cases = [
            ("10 20 30 40 50\n", [40, 30, 20]),
            ("1 2 3 4\n", [3, 2]),
            ("7 8 9 10 11 12\n", [11, 10, 9, 8]),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines:
                return False, "未偵測到任何輸出。"
            if _extract_ints(lines[-1]) != exp:
                return False, f"中間反轉結果不符，預期：{' '.join(str(k) for k in exp)}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『練習 10.1.3』。")

    def _chk_prac4(g):
        cell = _find_cell(
            "練習 10.1.4",
            lambda c: _has_io(c) and _has_tuple_usage(c) and ("INVALID" not in c["unparsed"]) and _has_call(c, "len"),
        )
        if cell is None:
            return False, "請完成並執行『練習 10.1.4：黑名單過濾封裝機』。"
        cases = [
            ("10 20 30 20 50\n20\n", (3, [10, 30, 50])),
            ("5 5 5\n5\n", (0, [])),
            ("1 2 3 4\n9\n", (4, [1, 2, 3, 4])),
        ]

        def _cmp(out, exp):
            exp_len, exp_items = exp
            lines = _non_empty_lines(out)
            if not lines:
                return False, "請至少輸出過濾後長度。"
            if _extract_ints(lines[0]) != [exp_len]:
                return False, f"第一行長度不符，預期：{exp_len}。"
            if exp_len == 0:
                if len(lines) >= 2 and _extract_ints(lines[1]):
                    return False, "全部過濾掉時第二行應為空行。"
            else:
                if len(lines) < 2 or _extract_ints(lines[1]) != exp_items:
                    return False, f"第二行內容不符，預期：{' '.join(str(k) for k in exp_items)}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『練習 10.1.4』。")

    def _chk_prac5(g):
        cell = _find_cell(
            "練習 10.1.5",
            lambda c: _has_io(c)
            and _has_tuple_usage(c)
            and ("TIE" not in c["unparsed"])
            and ("TUPLE" not in c["unparsed"])
            and ("YES" not in c["unparsed"])
            and ("INVALID" not in c["unparsed"])
            and not _has_call(c, "abs")
            and not _has_call(c, "max")
            and not _has_slice(c)
            and not any(isinstance(n, (ast.Mult, ast.FloorDiv)) for n in ast.walk(c["tree"])),
        )
        if cell is None:
            return False, "請完成並執行『練習 10.1.5：選手全能競賽解包計算機』。"
        if not _has_tuple_usage(cell):
            return False, "請使用元組打包或解包處理四筆資料。"
        cases = [
            ("Tom 85 90 95\n", ("Tom", 270)),
            ("Leo 100 70 80\n", ("Leo", 250)),
            ("Ada 60 65 75\n", ("Ada", 200)),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if len(lines) < 2:
                return False, "請輸出兩行：第一行為選手姓名，第二行為總分。"
            if lines[0] != exp[0] or _extract_ints(lines[1]) != [exp[1]]:
                return False, f"輸出不符，預期：{exp[0]} / {exp[1]}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『練習 10.1.5』。")

    def _chk_prac6(g):
        cell = _find_cell(
            "練習 10.1.6",
            lambda c: _has_io(c) and _has_call(c, "abs") and _has_tuple_usage(c),
        )
        if cell is None:
            return False, "請完成並執行『練習 10.1.6：曼哈頓兩點距離元組計算機』。"
        cases = [
            ("1 2\n4 6\n", 7),
            ("0 0\n3 3\n", 6),
            ("-2 5\n3 -1\n", 11),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != [exp]:
                return False, f"曼哈頓距離不符，預期：{exp}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『練習 10.1.6』。")

    # --------------------------------------------------------------------------
    # 挑戰題（6 題共 25 分，全部 input() 沙盒多組對拍）
    # --------------------------------------------------------------------------
    def _chk_chal1(g):
        cell = _find_cell(
            "挑戰 10.1.1",
            lambda c: _has_io(c) and _has_call(c, "max") and _has_call(c, "min"),
        )
        if cell is None:
            return False, "請完成並執行『挑戰 10.1.1：極值守門員與安全性檢測』。"
        cases = [
            ("70 85 90 60\n", ([90, 60], [30])),
            ("100 100 100 100\n", ([100, 100], [0])),
            ("55 92 48 80\n", ([92, 48], [44])),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if len(lines) < 2:
                return False, "請輸出兩行：第一行為最高分與最低分，第二行為全距差距。"
            if _extract_ints(lines[0]) != exp[0] or _extract_ints(lines[1]) != exp[1]:
                return False, f"輸出不符，預期：{exp[0]} / {exp[1]}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『挑戰 10.1.1』。")

    def _chk_chal2(g):
        cell = _find_cell(
            "挑戰 10.1.2",
            lambda c: _has_io(c)
            and _has_tuple_usage(c)
            and ("elif" in c["unparsed"])
            and ("== 0" in c["unparsed"])
            and ("== 1" in c["unparsed"]),
        )
        if cell is None:
            return False, "請完成並執行『挑戰 10.1.2：空元組與多元素動態構造』。"
        cases = [
            ("0\n", [0]),
            ("1\n99\n", [99, 1]),
            ("4\n10 20 30 45\n", [55]),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != exp:
                return False, f"輸出不符，預期：{' '.join(str(k) for k in exp)}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『挑戰 10.1.2』。")

    def _chk_chal3(g):
        cell = _find_cell(
            "挑戰 10.1.3",
            lambda c: _has_io(c) and ("YES" in c["unparsed"]) and ("NO" in c["unparsed"]),
        )
        if cell is None:
            return False, "請完成並執行『挑戰 10.1.3：迴文元組檢測器』。"
        cases = [
            ("1 2 3 2 1\n", "YES"),
            ("1 2 3 4\n", "NO"),
            ("5 6 6 5\n", "YES"),
            ("1 2 9 3 1\n", "NO"),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines or lines[-1].upper() != exp:
                return False, f"迴文判斷不符，預期：{exp}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『挑戰 10.1.3』。")

    def _chk_chal4(g):
        cell = _find_cell(
            "挑戰 10.1.4",
            lambda c: _has_io(c) and ("INVALID" in c["unparsed"]),
        )
        if cell is None:
            return False, "請完成並執行『挑戰 10.1.4：元組指定位置就地替換模擬器』。"
        cases = [
            ("10 20 30 40\n2 99\n", [10, 20, 99, 40]),
            ("10 20 30\n3 99\n", "INVALID"),
            ("10 20 30\n-1 99\n", "INVALID"),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines:
                return False, "未偵測到任何輸出。"
            if exp == "INVALID":
                if lines[-1].upper() != "INVALID":
                    return False, "索引超出範圍（含負數或 >= len）時請輸出 'INVALID'。"
            else:
                if _extract_ints(lines[-1]) != exp:
                    return False, f"替換後輸出不符，預期：{' '.join(str(k) for k in exp)}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『挑戰 10.1.4』。")

    def _chk_chal5(g):
        cell = _find_cell(
            "挑戰 10.1.5",
            lambda c: _has_io(c) and ("TIE" in c["unparsed"]),
        )
        if cell is None:
            return False, "請完成並執行『挑戰 10.1.5：兩人對戰成績解包判定器』。"
        cases = [
            ("Amy 10 20 30\nBob 15 15 20\n", "Amy 60"),
            ("Amy 10 10 10\nBob 20 15 5\n", "Bob 40"),
            ("Amy 10 20 30\nBob 20 20 20\n", "TIE"),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines or _norm_spaces(lines[-1]) != exp:
                return False, f"對戰結果不符，預期：{exp}。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『挑戰 10.1.5』。")

    def _chk_chal6(g):
        cell = _find_cell(
            "挑戰 10.1.6",
            lambda c: _has_io(c) and ("//" in c["unparsed"]) and _has_tuple_usage(c),
        )
        if cell is None:
            return False, "請完成並執行『挑戰 10.1.6：多點軌跡中心點計算』。"
        cases = [
            ("3\n0 0\n3 6\n6 9\n", [3, 5]),
            ("3\n1 2\n2 4\n4 6\n", [2, 4]),
            ("2\n-3 -5\n2 4\n", [-1, -1]),
        ]

        def _cmp(out, exp):
            lines = _non_empty_lines(out)
            if not lines or _extract_ints(lines[-1]) != exp:
                return False, f"平均重心點不符，預期：({exp[0]}, {exp[1]})。"
            return True, ""

        return _run_cases(cell, cases, _cmp, "請完成並執行『挑戰 10.1.6』。")

    test_cases = [
        ("10-1-1", "範例題", "體驗串列可變 vs 元組不可變", 5, ["demo_mylst", "demo_mytpl"], _chk_ex1),
        ("10-1-1", "填空題", "安全讀取元組資料", 5, ["port", "stts101"], _chk_fill1),
        ("10-1-1", "練習題", "不可變常數守護者", 5, [], _chk_prac1),
        ("10-1-1", "挑戰題", "極值守門員與安全性檢測", 5, [], _chk_chal1),

        ("10-1-2", "範例題", "揭開單元素逗號陷阱", 4, ["demo_tempt", "demo_ntpl", "demo_rltpl"], _chk_ex2),
        ("10-1-2", "填空題", "修復單元素元組宣告", 4, ["num_val101", "single_t"], _chk_fill2),
        ("10-1-2", "練習題", "元組型態與長度量測儀", 4, [], _chk_prac2),
        ("10-1-2", "挑戰題", "空元組與多元素動態構造", 4, [], _chk_chal2),

        ("10-1-3", "範例題", "元組正負索引與切片操作", 4, ["demo_wkdy", "demo_rdys"], _chk_ex3),
        ("10-1-3", "填空題", "切片提取週末與反轉平日", 4, ["weekend", "wkdy_rev"], _chk_fill3),
        ("10-1-3", "練習題", "數列頭尾裁切與中間反轉器", 4, [], _chk_prac3),
        ("10-1-3", "挑戰題", "迴文元組檢測器", 4, [], _chk_chal3),

        ("10-1-4", "範例題", "元組與串列雙向互轉實戰", 4, ["demo_nt101"], _chk_ex4),
        ("10-1-4", "填空題", "轉串列排序後重新封裝", 4, ["work_list", "sorted_t"], _chk_fill4),
        ("10-1-4", "練習題", "黑名單過濾封裝機", 4, [], _chk_prac4),
        ("10-1-4", "挑戰題", "元組指定位置就地替換模擬器", 4, [], _chk_chal4),

        ("10-1-5", "範例題", "元組解包賦值與迴圈走訪", 4, ["demo_uinf", "demo_name", "demo_s101"], _chk_ex5),
        ("10-1-5", "填空題", "三維座標解包與曼哈頓距離", 4, ["px", "py", "pz", "manh_dst"], _chk_fill5),
        ("10-1-5", "練習題", "選手全能競賽解包計算機", 4, [], _chk_prac5),
        ("10-1-5", "挑戰題", "兩人對戰成績解包判定器", 4, [], _chk_chal5),

        ("10-1-6", "範例題", "二維座標元組封裝與地圖", 4, ["demo_gd101"], _chk_ex6),
        ("10-1-6", "填空題", "座標元組走訪與四邊界檢驗", 4, ["insd_cnt"], _chk_fill6),
        ("10-1-6", "練習題", "曼哈頓兩點距離元組計算機", 4, [], _chk_prac6),
        ("10-1-6", "挑戰題", "多點軌跡中心點計算", 4, [], _chk_chal6),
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
    print(" 📊 《PythAPCS123》單元 10-1：元組特性、建立與不可變保護機制 —— 自動評分報告")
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
        "unit": "10-1",
        "unit_title": "元組特性、建立與不可變保護機制",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_10_1.py",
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
auto_grade_unit_10_1()

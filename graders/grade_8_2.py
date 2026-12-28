# ==============================================================================
# 🧪 《PythAPCS123》單元 8-2：串列切片與切片賦值 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_8_2.py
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
NOTEBOOK_FILE = "PythAPCS123_8-2_list_slicing_and_slice_assignment.ipynb"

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


def auto_grade_unit_8_2(env=None):
    import io
    import re
    import copy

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

    def _has_comment(cell, marker):
        return marker in _comment_lines(cell["src"])

    ALL_TAGS = (
        "中間幹部名單抽取器",
        "三等分切分器",
        "隊員奇偶分組出勤儀",
        "前後交換洗牌術",
        "數列倒序廣播器",
        "迴文數列判定",
        "密碼金庫核心代碼批次更新",
        "區間字串批次大翻轉",
        "異常數據拔除儀",
        "緩衝區消費循環模擬器",
    )

    def _is_tagged_other(cell, own_tag):
        cm = _comment_lines(cell["src"])
        return any(t != own_tag and t in cm for t in ALL_TAGS)

    def _find_by_tag_or_fallback(tag, fallback_pred):
        c = _latest_cell(cells, lambda c: _has_comment(c, tag))
        if c is not None:
            return c
        return _latest_cell(cells, lambda c: not _is_tagged_other(c, tag) and fallback_pred(c))

    def _str_literals(tree):
        return [
            n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
        ]

    def _has_str_lit(tree, token):
        return any(token in s for s in _str_literals(tree))

    def _has_node(tree, node_types):
        return any(isinstance(n, node_types) for n in ast.walk(tree))

    def _slice_count(tree):
        return sum(1 for n in ast.walk(tree) if isinstance(n, ast.Slice))

    def _slice_assign_count(tree, empty_only=False):
        cnt = 0
        for n in ast.walk(tree):
            if isinstance(n, ast.Assign):
                if any(isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Slice) for t in n.targets):
                    if not empty_only or (isinstance(n.value, ast.List) and len(n.value.elts) == 0):
                        cnt += 1
        return cnt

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
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                nm = stmt.targets[0].id
                if nm in overrides and nm not in replaced:
                    replaced.add(nm)
                    val_node = ast.parse(repr(overrides[nm]), mode="eval").body
                    new_stmt = ast.Assign(
                        targets=[ast.Name(id=nm, ctx=ast.Store())],
                        value=val_node,
                    )
                    ast.copy_location(new_stmt, stmt)
                    ast.fix_missing_locations(new_stmt)
                    new_body.append(new_stmt)
                    continue
            new_body.append(stmt)
        t.body = new_body
        ast.fix_missing_locations(t)
        return _run_sandbox(t)

    def _demo_check(names, value_check, ok_msg, fail_msg):
        if value_check(env):
            return (True, ok_msg)
        c = _latest_cell(cells, lambda c: names <= c["top_names"], include_demo=True)
        if c is not None:
            ok, _, ns = _run_sandbox(c["tree"])
            if ok and value_check(ns):
                return (True, ok_msg)
        return (False, fail_msg)

    def _fill_slice(var_names, orig_check, ov_map, ov_check, ok_msg, fail_msg, require_slice_assign=False, require_empty=False):
        c = _latest_cell(cells, lambda c: var_names <= c["top_names"])
        if c is not None:
            if _slice_count(c["tree"]) == 0:
                return (False, fail_msg)
            if require_slice_assign and _slice_assign_count(c["tree"], empty_only=require_empty) == 0:
                return (False, fail_msg)
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], ov_map)
            if ok1 and orig_check(ns1) and ok2 and ov_check(ns2):
                return (True, ok_msg)
            return (False, fail_msg)
        if orig_check(env):
            return (True, ok_msg)
        return (False, fail_msg)

    # --- 練習題 ---
    def _chk_821_prac(g):
        c = _find_by_tag_or_fallback(
            "中間幹部名單抽取器",
            lambda c: ("members" in c["top_names"] and _slice_count(c["tree"]) >= 1 and _has_node(c["tree"], ast.Starred)),
        )
        if c is None or _slice_count(c["tree"]) == 0 or not _has_node(c["tree"], ast.Starred):
            return (False, "請使用切片 members[1:4] 抽出核心幹部並以 print(*幹部) 輸出！")
        cases = [
            ("Alpha\nBravo\nCharlie\nDelta\nEcho\n", "Bravo Charlie Delta"),
            ("Tom\nJerry\nSpike\nTyke\nButch\n", "Jerry Spike Tyke"),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "幹部名單輸出不符，請確認切片為 [1:4] 並以 print(*...) 解包輸出！")
        return (True, "核心幹部名單切片抽取與解包輸出完全正確！")

    def _chk_822_prac(g):
        c = _find_by_tag_or_fallback(
            "隊員奇偶分組出勤儀",
            lambda c: ("team" in c["top_names"] and _slice_count(c["tree"]) >= 2 and _has_node(c["tree"], ast.Starred))
            or (_slice_count(c["tree"]) == 2 and _has_node(c["tree"], ast.Starred) and "::2" in c["clean"] and "1::2" in c["clean"]),
        )
        if c is None or _slice_count(c["tree"]) == 0 or not _has_node(c["tree"], ast.Starred):
            return (False, "請分別以 team[::2] 與 team[1::2] 輸出兩組名單！")
        cases = [
            ("101\n102\n103\n104\n105\n106\n", ["101 103 105", "102 104 106"]),
            ("1\n2\n3\n4\n5\n6\n", ["1 3 5", "2 4 6"]),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            if not ok or lines != exp:
                return (False, "分組輸出不符：第一行偶數索引 team[::2]，第二行奇數索引 team[1::2]！")
        return (True, "偶數軌 [::2] 與奇數軌 [1::2] 步進切片輸出完全正確！")

    def _chk_823_prac(g):
        c = _find_by_tag_or_fallback(
            "數列倒序廣播器",
            lambda c: ("nums" in c["top_names"] and _slice_count(c["tree"]) >= 1 and _has_node(c["tree"], ast.Starred))
            or (_slice_count(c["tree"]) == 1 and _has_node(c["tree"], ast.Starred) and "::-1" in c["clean"]
                and _slice_assign_count(c["tree"]) == 0 and not _has_str_lit(c["tree"], "PALINDROME")),
        )
        if c is None or _slice_count(c["tree"]) == 0 or not _has_node(c["tree"], ast.Starred):
            return (False, "請分別以 print(*nums) 與 print(*nums[::-1]) 輸出兩行！")
        cases = [
            ("10\n20\n30\n40\n50\n", ["10 20 30 40 50", "50 40 30 20 10"]),
            ("9\n7\n5\n3\n1\n", ["9 7 5 3 1", "1 3 5 7 9"]),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            if not ok or lines != exp:
                return (False, "正倒序輸出不符：第一行正序、第二行倒序！")
        return (True, "正序與 [::-1] 倒序兩行輸出完全正確！")

    def _chk_824_prac(g):
        c = _find_by_tag_or_fallback(
            "密碼金庫核心代碼批次更新",
            lambda c: ("vault" in c["top_names"] and _slice_assign_count(c["tree"]) >= 1)
            or (_slice_assign_count(c["tree"]) >= 1 and _slice_assign_count(c["tree"], empty_only=True) == 0
                and "inventory" not in c["top_names"] and not _has_node(c["tree"], ast.Starred)),
        )
        if c is None or _slice_assign_count(c["tree"]) == 0:
            return (False, "請以 vault[1:4] = [輸入的3數] 批次更新中間代碼並印出！")
        cases = [("7\n8\n9\n", "[1, 7, 8, 9, 9]"), ("5\n5\n5\n", "[1, 5, 5, 5, 9]")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "金庫更新輸出不符，請確認 vault[1:4] 替換為輸入的三個整數！")
        return (True, "金庫核心代碼批次更新輸出完全正確！")

    def _chk_825_prac(g):
        c = _find_by_tag_or_fallback(
            "異常數據拔除儀",
            lambda c: ("sensor" in c["top_names"] and _slice_assign_count(c["tree"], empty_only=True) >= 1)
            or (_slice_assign_count(c["tree"], empty_only=True) == 1 and "queue" not in c["top_names"]
                and not _has_str_lit(c["tree"], "Buffer len:")),
        )
        if c is None or _slice_assign_count(c["tree"], empty_only=True) == 0:
            return (False, "請使用切片賦值 sensor[1:4] = [] 將中間雜訊拔除並印出！")
        cases = [
            ({"sensor": [10, 999, 999, 999, 50]}, "[10, 50]"),
            ({"sensor": [100, 999, 999, 999, 200]}, "[100, 200]"),
        ]
        for ov, exp in cases:
            ok, out, _ = _run_with_overrides(c["tree"], ov)
            if not ok or out.strip() != exp:
                return (False, "淨化結果不符，請確認使用 sensor[1:4] = [] 移除中間 3 筆雜訊！")
        return (True, "連續異常數據批次拔除輸出完全正確！")

    # --- 挑戰題 ---
    def _chk_821_chal(g):
        c = _find_by_tag_or_fallback(
            "三等分切分器",
            lambda c: ("six_pack" in c["top_names"] and _slice_count(c["tree"]) >= 3)
            or (_slice_count(c["tree"]) >= 3 and _has_node(c["tree"], ast.Starred)
                and _slice_assign_count(c["tree"]) == 0),
        )
        if c is None or _slice_count(c["tree"]) < 3 or not _has_node(c["tree"], ast.Starred):
            return (False, "請以 six_pack[0:2], six_pack[2:4], six_pack[4:6] 等分為三組並以 print(*...) 印出！")
        cases = [
            ("10\n20\n30\n40\n50\n60\n", ["10 20", "30 40", "50 60"]),
            ("1\n2\n3\n4\n5\n6\n", ["1 2", "3 4", "5 6"]),
        ]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            if not ok or lines != exp:
                return (False, "三等分輸出不符，請確認三行各印 2 個元素！")
        return (True, "六元素三等分區間切片輸出完全正確！")

    def _chk_822_chal(g):
        c = _find_by_tag_or_fallback(
            "前後交換洗牌術",
            lambda c: ("deck" in c["top_names"] and _slice_count(c["tree"]) >= 2 and _has_node(c["tree"], ast.Starred)),
        )
        if c is None or _slice_count(c["tree"]) == 0 or not _has_node(c["tree"], ast.Starred):
            return (False, "請使用切片將 deck 前半段與後半段位置對調後以 print(*...) 印出！")
        cases = [("1\n2\n3\n4\n", "3 4 1 2"), ("7\n8\n9\n10\n", "9 10 7 8")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "前後交換輸出不符（例如 1, 2, 3, 4 → 3 4 1 2）！")
        return (True, "前後對半洗牌組裝與輸出完全正確！")

    def _chk_823_chal(g):
        c = _find_by_tag_or_fallback(
            "迴文數列判定",
            lambda c: _has_str_lit(c["tree"], "PALINDROME LIST") and _has_str_lit(c["tree"], "NOT PALINDROME"),
        )
        if c is None or _slice_count(c["tree"]) == 0:
            return (False, "請檢驗 pal_five == pal_five[::-1]，輸出 PALINDROME LIST 或 NOT PALINDROME！")
        cases = [("1\n2\n3\n2\n1\n", "PALINDROME LIST"), ("1\n2\n3\n4\n5\n", "NOT PALINDROME")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "迴文數列判定不符！")
        return (True, "迴文數列比對與分支輸出完全正確！")

    def _chk_824_chal(g):
        c = _find_by_tag_or_fallback(
            "區間字串批次大翻轉",
            lambda c: ("mid_words" in c["top_names"] and _slice_assign_count(c["tree"]) >= 1)
            or (_slice_assign_count(c["tree"]) >= 1 and _has_node(c["tree"], ast.Starred)),
        )
        if c is None or _slice_assign_count(c["tree"]) == 0 or not _has_node(c["tree"], ast.Starred):
            return (False, "請以 mid_words[1:4] = mid_words[1:4][::-1] 就地反轉回填並以 print(*...) 印出！")
        cases = [("A\nB\nC\nD\nE\n", "A D C B E"), ("1\n2\n3\n4\n5\n", "1 4 3 2 5")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "區間反轉輸出不符（例如 A B C D E → A D C B E）！")
        return (True, "子區間切片提取、反轉與回填輸出完全正確！")

    def _chk_825_chal(g):
        c = _find_by_tag_or_fallback(
            "緩衝區消費循環模擬器",
            lambda c: _has_str_lit(c["tree"], "Buffer len:") or ("buffer" in c["top_names"] and _slice_assign_count(c["tree"], empty_only=True) >= 2),
        )
        if c is None or _slice_assign_count(c["tree"], empty_only=True) < 2:
            return (False, "請依序執行局部消費（buffer[:2] = []）與全清空（buffer[:] = []）兩階段切片刪除！")
        cases = [
            ({"buffer": [10, 20, 30, 40]}, "Buffer len: 0, content: []"),
            ({"buffer": [1, 2, 3, 4, 5]}, "Buffer len: 3, content: [3, 4, 5]"),
        ]
        for ov, exp in cases:
            ok, out, _ = _run_with_overrides(c["tree"], ov)
            norm = re.sub(r"\s*,\s*", ", ", out.strip())
            if not ok or norm != exp:
                return (False, "緩衝區狀態輸出不符，請確認剩餘長度為 2 時才執行 buffer[:] = []！")
        return (True, "局部消費與全面清空兩階段切片刪除完全正確！")

    test_cases = [
        # 8-2-1
        ("8-2-1", "範例題", "串列基礎切片範例 (demo_msc, demo_sfsub)", 5, ("demo_msc", "demo_sfsub"),
         lambda g: _demo_check(
             {"demo_msc", "demo_sfsub"},
             lambda ns: ns.get("demo_msc") == [85, 100, 77] and ns.get("demo_sfsub") == [60, 88],
             "已成功執行 8-2-1 範例程式！",
             "請點擊 8-2-1 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-2-1", "填空題", "基礎左閉右開切片 alphabet[1:4] (sub_ltr)", 5, ("sub_ltr",),
         lambda g: _fill_slice(
             {"alphabet", "sub_ltr"},
             lambda ns: ns.get("sub_ltr") == ["B", "C", "D"],
             {"alphabet": [0, 1, 2, 3, 4]},
             lambda ns: ns.get("sub_ltr") == [1, 2, 3],
             "基礎左閉右開切片 alphabet[1:4] 提取正確！",
             "請在 8-2-1 填空題空格填入起點 1 與終點 4！"
         )),
        ("8-2-1", "練習題", "中間幹部名單抽取器 (members[1:4] 與星號解包)", 5, (), _chk_821_prac),
        ("8-2-1", "挑戰題", "三等分切分器 (six_pack)", 5, (), _chk_821_chal),

        # 8-2-2
        ("8-2-2", "範例題", "省略起訖與步進切片範例 (demo_fhlf, demo_eii, demo_oii)", 5, ("demo_fhlf", "demo_bhlf", "demo_eii", "demo_oii"),
         lambda g: _demo_check(
             {"demo_fhlf", "demo_bhlf", "demo_eii", "demo_oii"},
             lambda ns: (ns.get("demo_fhlf") == [10, 20, 30] and ns.get("demo_bhlf") == [40, 50, 60]
                         and ns.get("demo_eii") == [10, 30, 50] and ns.get("demo_oii") == [20, 40, 60]),
             "已成功執行 8-2-2 範例程式！",
             "請點擊 8-2-2 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-2-2", "填空題", "省略終點之切片 nums_list[2:] (remaining)", 5, ("remaining",),
         lambda g: _fill_slice(
             {"nums_list", "remaining"},
             lambda ns: ns.get("remaining") == [300, 400, 500],
             {"nums_list": [1, 2, 3, 4]},
             lambda ns: ns.get("remaining") == [3, 4],
             "省略終點之切片 nums_list[2:] 截取成功！",
             "請在 8-2-2 填空題填入起點 2 截取至尾端！"
         )),
        ("8-2-2", "練習題", "隊員奇偶分組出勤儀 (team[::2] 與 team[1::2])", 5, (), _chk_822_prac),
        ("8-2-2", "挑戰題", "前後交換洗牌術 (deck)", 5, (), _chk_822_chal),

        # 8-2-3
        ("8-2-3", "範例題", "串列反轉範例 (demo_rlst)", 5, ("demo_rlst",),
         lambda g: _demo_check(
             {"demo_rlst"},
             lambda ns: ns.get("demo_rlst") == [50, 40, 30, 20, 10],
             "已成功執行 8-2-3 範例程式！",
             "請點擊 8-2-3 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-2-3", "填空題", "全串列反轉切片 ranks[::-1] (rev_ranks)", 5, ("rev_ranks",),
         lambda g: _fill_slice(
             {"ranks", "rev_ranks"},
             lambda ns: ns.get("rev_ranks") == [3, 2, 1],
             {"ranks": [7, 8, 9]},
             lambda ns: ns.get("rev_ranks") == [9, 8, 7],
             "ranks[::-1] 全串列反轉完全正確！",
             "請在 8-2-3 填空題中括號內填入 ::-1！"
         )),
        ("8-2-3", "練習題", "數列倒序廣播器 (print(*nums) 與 print(*nums[::-1]))", 5, (), _chk_823_prac),
        ("8-2-3", "挑戰題", "迴文數列判定 (pal_five)", 5, (), _chk_823_chal),

        # 8-2-4
        ("8-2-4", "範例題", "切片賦值替換與伸縮範例 (demo_nums)", 5, ("demo_nums",),
         lambda g: _demo_check(
             {"demo_nums"},
             lambda ns: ns.get("demo_nums") == [0, 401, 402, 403, 50],
             "已成功執行 8-2-4 範例程式！",
             "請點擊 8-2-4 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-2-4", "填空題", "切片賦值批次替換 inventory[1:3] = [...]", 5, ("inventory",),
         lambda g: _fill_slice(
             {"inventory"},
             lambda ns: ns.get("inventory") == ["Wood", "Silver", "Diamond", "Gold"],
             {"inventory": ["A", "B", "C", "D"]},
             lambda ns: ns.get("inventory") == ["A", "Silver", "Diamond", "D"],
             "切片批次替換 inventory[1:3] = ['Silver', 'Diamond'] 成功！",
             "請在 8-2-4 填空題填入切片區間 1:3！",
             require_slice_assign=True,
         )),
        ("8-2-4", "練習題", "密碼金庫核心代碼批次更新 (vault[1:4] = [...])", 5, (), _chk_824_prac),
        ("8-2-4", "挑戰題", "區間字串批次大翻轉 (mid_words)", 5, (), _chk_824_chal),

        # 8-2-5
        ("8-2-5", "範例題", "切片局部刪除與全面清空範例 (demo_tasks)", 5, ("demo_tasks",),
         lambda g: _demo_check(
             {"demo_tasks", "demo_oid"},
             lambda ns: ns.get("demo_tasks") == [],
             "已成功執行 8-2-5 範例程式！",
             "請點擊 8-2-5 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-2-5", "填空題", "切片賦值刪除前段元素 queue[:2] = []", 5, ("queue",),
         lambda g: _fill_slice(
             {"queue"},
             lambda ns: ns.get("queue") == [3, 4, 5],
             {"queue": [9, 8, 7, 6]},
             lambda ns: ns.get("queue") == [7, 6],
             "切片刪除 queue[:2] = [] 完全正確！",
             "請在 8-2-5 填空題等號右側填入空串列 []！",
             require_slice_assign=True,
             require_empty=True,
         )),
        ("8-2-5", "練習題", "異常數據拔除儀 (sensor[1:4] = [])", 5, (), _chk_825_prac),
        ("8-2-5", "挑戰題", "緩衝區消費循環模擬器 (buffer)", 5, (), _chk_825_chal),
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
        badge = '🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通左閉右開切片、步進分離、[::-1] 反轉與切片賦值增刪替換，序列手術刀大師！'
    elif total_score >= 80:
        badge = '🥈 卓越冒險者（銀牌徽章 🥈）—— 表現優異，切片賦值與反轉邏輯條理分明！'
    elif total_score >= 60:
        badge = '🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目微調切片邊界與賦值語法！'
    else:
        badge = '🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 8-2：串列切片與切片賦值 —— 自動評分報告")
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
        "unit": "8-2",
        "unit_title": "串列切片與切片賦值",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_8_2.py",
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
auto_grade_unit_8_2()

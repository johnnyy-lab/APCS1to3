# ==============================================================================
# 🧪 《PythAPCS123》單元 8-6：串列參照與淺拷貝 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_8_6.py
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
NOTEBOOK_FILE = "PythAPCS123_8-6_list_reference_and_shallow_copy.ipynb"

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


def auto_grade_unit_8_6(env=None):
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


    def _collect_target_names(target):
        names = set()
        if isinstance(target, ast.Name):
            names.add(target.id)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for elt in target.elts:
                names.update(_collect_target_names(elt))
        elif isinstance(target, ast.Starred):
            names.update(_collect_target_names(target.value))
        return names

    def _top_assigned_names(tree):
        names = set()
        for stmt in tree.body:
            if isinstance(stmt, ast.Assign):
                for t in stmt.targets:
                    names.update(_collect_target_names(t))
            elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
                names.update(_collect_target_names(stmt.target))
            elif isinstance(stmt, ast.For):
                names.update(_collect_target_names(stmt.target))
        return names

    def _all_assigned_names(tree):
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for t in node.targets:
                    names.update(_collect_target_names(t))
            elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
                names.update(_collect_target_names(node.target))
            elif isinstance(node, ast.For):
                names.update(_collect_target_names(node.target))
        return names

    def _is_name(node, name):
        return isinstance(node, ast.Name) and node.id == name

    def _is_const_num(node, value):
        return (
            isinstance(node, ast.Constant)
            and type(node.value) in (int, float)
            and node.value == value
        )

    def _is_const_str(node, value=None):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            return False
        return True if value is None else node.value == value

    def _is_num(val):
        return isinstance(val, (int, float)) and not isinstance(val, bool)

    def _safe_sum(seq):
        total = 0
        for v in seq:
            total += v
        return total

    def _is_subscript_of(node, var_name):
        return isinstance(node, ast.Subscript) and _is_name(node.value, var_name)

    def _is_full_slice_of(node, var_name):
        return (
            _is_subscript_of(node, var_name)
            and isinstance(node.slice, ast.Slice)
            and node.slice.lower is None
            and node.slice.upper is None
            and node.slice.step is None
        )

    def _is_copy_call_of(node, var_name):
        return (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "copy"
            and _is_name(node.func.value, var_name)
            and not node.args
            and not node.keywords
        )

    def _is_list_call_of(node, var_name):
        return (
            isinstance(node, ast.Call)
            and _is_name(node.func, "list")
            and len(node.args) == 1
            and _is_name(node.args[0], var_name)
            and not node.keywords
        )

    def _has_independent_copy_of(tree, var_name):
        return any(
            _is_copy_call_of(n, var_name)
            or _is_full_slice_of(n, var_name)
            or _is_list_call_of(n, var_name)
            for n in ast.walk(tree)
        )

    def _is_method_call(node, obj_name, method_name):
        return (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == method_name
            and _is_name(node.func.value, obj_name)
        )

    def _has_simple_assign(tree, target_name, source_name):
        return any(
            isinstance(n, ast.Assign)
            and any(_is_name(t, target_name) for t in n.targets)
            and _is_name(n.value, source_name)
            for n in ast.walk(tree)
        )

    def _has_compare_pair(tree, a, b, op_type):
        for node in ast.walk(tree):
            if isinstance(node, ast.Compare):
                operands = [node.left] + node.comparators
                for idx, op in enumerate(node.ops):
                    if isinstance(op, op_type):
                        l_node, r_node = operands[idx], operands[idx + 1]
                        if (_is_name(l_node, a) and _is_name(r_node, b)) or (
                            _is_name(l_node, b) and _is_name(r_node, a)
                        ):
                            return True
        return False

    def _print_calls(tree):
        return [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call) and _is_name(node.func, "print")
        ]

    def _print_mentions_name(tree, name):
        for p in _print_calls(tree):
            if any(isinstance(sub, ast.Name) and sub.id == name for sub in ast.walk(p)):
                return True
        return False

    def _expr_contains_str(node, text):
        return any(
            isinstance(sub, ast.Constant) and isinstance(sub.value, str) and text in sub.value
            for sub in ast.walk(node)
        )

    def _is_zero_index(sl):
        return _is_const_num(sl, 0)

    def _is_last_index(sl, list_len):
        if isinstance(sl, ast.UnaryOp) and isinstance(sl.op, ast.USub) and _is_const_num(sl.operand, 1):
            return True
        if isinstance(sl, ast.BinOp) and isinstance(sl.op, ast.Sub) and _is_const_num(sl.right, 1):
            if isinstance(sl.left, ast.Call) and _is_name(sl.left.func, "len"):
                return True
        if _is_const_num(sl, list_len - 1) and list_len - 1 > 0:
            return True
        return False

    def _has_discount_80(tree):
        for sub in ast.walk(tree):
            if isinstance(sub, ast.AugAssign) and isinstance(sub.op, ast.Mult) and _is_const_num(sub.value, 0.8):
                return True
            if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.Mult):
                if _is_const_num(sub.left, 0.8) or _is_const_num(sub.right, 0.8):
                    return True
                for side in (sub.left, sub.right):
                    if isinstance(side, ast.BinOp) and isinstance(side.op, ast.Div):
                        if (_is_const_num(side.left, 8) and _is_const_num(side.right, 10)) or (
                            _is_const_num(side.left, 80) and _is_const_num(side.right, 100)
                        ):
                            return True
            if isinstance(sub, ast.BinOp) and isinstance(sub.op, (ast.FloorDiv, ast.Div)):
                if isinstance(sub.left, ast.BinOp) and isinstance(sub.left.op, ast.Mult):
                    if _is_const_num(sub.right, 10) and (
                        _is_const_num(sub.left.left, 8) or _is_const_num(sub.left.right, 8)
                    ):
                        return True
                    if _is_const_num(sub.right, 100) and (
                        _is_const_num(sub.left.left, 80) or _is_const_num(sub.left.right, 80)
                    ):
                        return True
        return False

    def _has_gt_200(tree):
        for node in ast.walk(tree):
            if isinstance(node, ast.Compare):
                operands = [node.left] + node.comparators
                for idx, op in enumerate(node.ops):
                    l_node, r_node = operands[idx], operands[idx + 1]
                    if isinstance(op, ast.Gt) and _is_const_num(r_node, 200):
                        return True
                    if isinstance(op, ast.Lt) and _is_const_num(l_node, 200):
                        return True
        return False

    def _has_sub_add_const(node, var_name, val, is_add):
        op_cls = ast.Add if is_add else ast.Sub
        if (
            isinstance(node, ast.AugAssign)
            and _is_subscript_of(node.target, var_name)
            and isinstance(node.op, op_cls)
            and _is_const_num(node.value, val)
        ):
            return True
        if isinstance(node, ast.Assign) and any(_is_subscript_of(t, var_name) for t in node.targets):
            rhs = node.value
            if isinstance(rhs, ast.BinOp) and isinstance(rhs.op, op_cls):
                if _is_subscript_of(rhs.left, var_name) and _is_const_num(rhs.right, val):
                    return True
                if is_add and _is_const_num(rhs.left, val) and _is_subscript_of(rhs.right, var_name):
                    return True
        return False

    def _has_call_name(tree, func_name):
        return any(
            isinstance(n, ast.Call) and _is_name(n.func, func_name)
            for n in ast.walk(tree)
        )

    input_history = env.get("_ih", env.get("In", []))
    has_ih = isinstance(input_history, list) and len(input_history) > 0
    cells = _parsed_cells(env)
    valid_cells = []
    for cell in cells:
        if cell["is_demo"]:
            continue
        tree = cell["tree"]
        valid_cells.append({
            "tree": tree,
            "code": cell["unparsed"],
            "compact": cell["clean"],
            "top_assigned": cell["top_names"],
            "assigned": _all_assigned_names(tree),
            "names": {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)},
        })

    def _last_cell(predicate):
        for entry in reversed(valid_cells):
            if predicate(entry):
                return entry
        return None

    def _check_8_6_1_fill(g):
        crt = g.get("crt")
        shrd = g.get("shrd_crt")
        if not (isinstance(crt, list) and shrd is crt and crt == ["筆電", "鍵盤", "滑鼠"]):
            return (False, "請在 8-6-1 填空題將 crt 賦值給 shrd_crt，並執行加入 \"滑鼠\"！")
        if not has_ih:
            return (True, "shrd_crt = crt 參照賦值與連動結果正確！")
        entry = _last_cell(lambda e: "shrd_crt" in e["assigned"] or "crt" in e["assigned"])
        if entry is None:
            return (False, "請在 8-6-1 填空題完成並執行 shrd_crt = crt！")
        tree = entry["tree"]
        has_alias = _has_simple_assign(tree, "shrd_crt", "crt")
        has_append = any(_is_method_call(n, "shrd_crt", "append") for n in ast.walk(tree))
        if has_alias and has_append:
            return (True, "shrd_crt = crt 參照賦值與 append 連動正確！")
        return (False, "請在 8-6-1 填空題空格將 crt 賦值給 shrd_crt！")

    def _check_8_6_1_practice(g):
        orig = g.get("orig_list")
        alias = g.get("alias_list")
        if not (isinstance(orig, list) and len(orig) >= 2 and alias is orig and orig[0] == 100 and orig[-1] == 99):
            return (False, "請設定 alias_list = orig_list，將 alias_list 首尾改為 100 與 99 並印出 orig_list！")
        entry = _last_cell(lambda e: "alias_list" in e["assigned"] or "orig_list" in e["assigned"])
        if entry is None:
            return (False, "請設定 alias_list = orig_list，修改 alias_list 的首尾元素並印出 orig_list！")
        tree = entry["tree"]
        has_alias = _has_simple_assign(tree, "alias_list", "orig_list")
        has_head = False
        has_tail = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for t in node.targets:
                    if _is_subscript_of(t, "alias_list"):
                        if _is_zero_index(t.slice):
                            has_head = True
                        if _is_last_index(t.slice, len(orig)):
                            has_tail = True
        if has_alias and has_head and has_tail and _print_mentions_name(tree, "orig_list"):
            return (True, "alias_list = orig_list 別名共用污染首尾修改驗證正確！")
        return (False, "請設定 alias_list = orig_list，修改 alias_list 的首尾元素並印出受到連動影響的 orig_list！")

    def _check_8_6_1_challenge(g):
        ps = g.get("player_stats")
        bk = g.get("backup")
        if not (isinstance(ps, list) and len(ps) > 0 and bk is ps):
            return (False, "請模擬 backup = player_stats，扣除生命值後輸出被污染的 backup！")
        entry = _last_cell(lambda e: "player_stats" in e["assigned"] or "backup" in e["assigned"])
        if entry is None:
            return (False, "請模擬 backup = player_stats，對 player_stats[0] 扣 40 後輸出 backup！")
        tree = entry["tree"]
        has_alias = _has_simple_assign(tree, "backup", "player_stats")
        has_deduct = any(
            _has_sub_add_const(n, "player_stats", 40, is_add=False)
            and (
                (_is_subscript_of(n.target, "player_stats") and _is_zero_index(n.target.slice))
                if isinstance(n, ast.AugAssign)
                else any(_is_subscript_of(t, "player_stats") and _is_zero_index(t.slice) for t in n.targets)
            )
            for n in ast.walk(tree)
        )
        if has_alias and has_deduct and _print_mentions_name(tree, "backup"):
            return (True, "遊戲存檔共用參照污染情境模擬正確！")
        return (False, "請模擬 backup = player_stats，對 player_stats[0] 扣 40 後輸出被污染的 backup！")

    def _check_8_6_2_fill(g):
        l1, l2, l3 = g.get("list1"), g.get("list2"), g.get("list3")
        if not (isinstance(l1, list) and isinstance(l2, list) and l1 == [10, 20] and l2 == [10, 20] and l1 is not l2 and l3 is l1):
            return (False, "請在 8-6-2 填空題依序填入 ==、is 與 is，並執行儲存格！")
        if not has_ih:
            return (True, "== 內容比對與 is 物件身分同一性填空結果正確！")
        entry = _last_cell(lambda e: "list1" in e["assigned"] or "list2" in e["assigned"] or "list3" in e["assigned"])
        if entry is None:
            return (False, "請在 8-6-2 填空題完成並執行三個空格（==、is、is）！")
        tree = entry["tree"]
        if (
            _has_compare_pair(tree, "list1", "list2", ast.Eq)
            and _has_compare_pair(tree, "list1", "list2", ast.Is)
            and _has_compare_pair(tree, "list1", "list3", ast.Is)
        ):
            return (True, "== 內容比對與兩組 is 物件身分同一性填空正確！")
        return (False, "請在 8-6-2 填空題依序填入 ==、is 與第三格 is！")

    def _check_8_6_2_practice(g):
        p, q, r = g.get("p"), g.get("q"), g.get("r086")
        if not (isinstance(p, list) and q is p and r == p and r is not p):
            return (False, "請建立 p、q = p、r086 = [同內容新串列]，並印出 p is q 與 p is r086！")
        entry = _last_cell(lambda e: "p" in e["assigned"] or "q" in e["assigned"] or "r086" in e["assigned"])
        if entry is None:
            return (False, "請分別印出 p is q 與 p is r086 的布林值結果！")
        tree = entry["tree"]
        if (
            _has_compare_pair(tree, "p", "q", ast.Is)
            and _has_compare_pair(tree, "p", "r086", ast.Is)
            and bool(_print_calls(tree))
        ):
            return (True, "p is q (True) 與 p is r086 (False) 印出正確！")
        return (False, "請分別印出 p is q 與 p is r086 的布林值結果！")

    def _check_8_6_2_challenge(g):
        items, alias, clone = g.get("items"), g.get("alias"), g.get("clone")
        if not (isinstance(items, list) and alias is items and clone == items and clone is not items):
            return (False, "請宣告 items、alias（同一物件）與 clone（內容相同但獨立副本），並印出檢驗結果！")
        entry = _last_cell(lambda e: "items" in e["assigned"] or "alias" in e["assigned"] or "clone" in e["assigned"])
        if entry is None:
            return (False, "請宣告 items、alias 與 clone，驗證同一性與相等性並印出！")
        tree = entry["tree"]
        if {"items", "alias", "clone"}.issubset(entry["assigned"]) and bool(_print_calls(tree)):
            return (True, "alias (同一物件) 與 clone (內容相同身分相異) 檢驗成功！")
        return (False, "請在同一個作答格宣告 items、alias 與 clone 並印出檢驗結果！")

    def _check_8_6_3_fill(g):
        sc, oc = g.get("safe_cart"), g.get("orgn_crt")
        if not (sc == ["牛奶", "麵包", "蘋果"] and oc == ["牛奶", "麵包", "糖果", "蘋果"] and sc is not oc):
            return (False, "請在 8-6-3 填空題空格填入方法名稱 copy！")
        if not has_ih:
            return (True, "使用 .copy() 建立獨立副本結果正確！")
        entry = _last_cell(lambda e: "safe_cart" in e["assigned"] or "orgn_crt" in e["assigned"])
        if entry is None:
            return (False, "請在 8-6-3 填空題完成並執行 orgn_crt.copy()！")
        if any(_is_copy_call_of(n, "orgn_crt") for n in ast.walk(entry["tree"])):
            return (True, "使用 orgn_crt.copy() 建立獨立副本成功！")
        return (False, "請在 8-6-3 填空題空格填入方法名稱 copy！")

    def _check_8_6_3_practice(g):
        sc, cv = g.get("sc086"), g.get("crvd_sc")
        if not (
            isinstance(sc, list)
            and len(sc) > 0
            and isinstance(cv, list)
            and cv is not sc
            and all(_is_num(v) for v in sc)
            and cv == [v + 10 for v in sc]
        ):
            return (False, "請使用 sc086.copy() 建立 crvd_sc，為每項加 10 分並依序印出兩份成績！")
        entry = _last_cell(lambda e: "sc086" in e["assigned"] or "crvd_sc" in e["assigned"])
        if entry is None:
            return (False, "請使用 sc086.copy() 建立副本並為副本加 10 分，依序印出兩份成績！")
        tree = entry["tree"]
        has_copy = any(_is_copy_call_of(n, "sc086") for n in ast.walk(tree))
        has_add10 = any(_has_sub_add_const(n, "crvd_sc", 10, is_add=True) for n in ast.walk(tree))
        if has_copy and has_add10 and bool(_print_calls(tree)):
            return (True, "copy() 調分副本與原成績單雙軌輸出正確！")
        return (False, "請使用 sc086.copy() 建立副本並為 crvd_sc 加 10 分後印出！")

    def _check_8_6_3_challenge(g):
        orig, promo = g.get("original_prices"), g.get("promo_prices")
        if not (
            isinstance(orig, list)
            and len(orig) > 0
            and isinstance(promo, list)
            and len(promo) == len(orig)
            and promo is not orig
            and all(_is_num(p) and _is_num(q) for p, q in zip(orig, promo))
        ):
            return (False, "請建立獨立副本 promo_prices 並將 > 200 商品打八折輸出！")
        for p, q in zip(orig, promo):
            if p > 200:
                if q not in (p * 8 // 10, int(p * 0.8), p * 0.8, p * 80 // 100):
                    return (False, "請將 > 200 的商品打八折（例如 price * 8 // 10），<= 200 維持原價！")
            else:
                if q != p:
                    return (False, "<= 200 的商品請維持原價，> 200 的商品才打八折！")
        entry = _last_cell(lambda e: "original_prices" in e["assigned"] or "promo_prices" in e["assigned"])
        if entry is None:
            return (False, "請建立獨立副本 promo_prices 並將 > 200 商品打八折輸出！")
        tree = entry["tree"]
        has_copy = _has_independent_copy_of(tree, "original_prices")
        has_branch = any(isinstance(n, (ast.If, ast.IfExp)) for n in ast.walk(tree))
        if has_copy and has_branch and _has_gt_200(tree) and _has_discount_80(tree) and bool(_print_calls(tree)):
            return (True, "獨立調價副本建構與條件八折計算正確！")
        return (False, "請建立獨立副本 promo_prices 並以條件判斷將 > 200 商品打八折後輸出！")

    def _check_8_6_4_fill(g):
        nw, w = g.get("new_words"), g.get("words")
        if not (w == ["python", "rocks"] and nw == ["PYTHON", "rocks"] and nw is not w):
            return (False, "請在 8-6-4 填空題中括號內填入冒號 : 完成全範圍切片複製！")
        if not has_ih:
            return (True, "全範圍切片 words[:] 複製結果正確！")
        entry = _last_cell(lambda e: "new_words" in e["assigned"] or "words" in e["assigned"])
        if entry is None:
            return (False, "請在 8-6-4 填空題完成並執行 words[:]！")
        if any(_is_full_slice_of(n, "words") for n in ast.walk(entry["tree"])):
            return (True, "全範圍切片 words[:] 複製完全正確！")
        return (False, "請在 8-6-4 填空題中括號內填入冒號 : 完成全範圍切片複製！")

    def _check_8_6_4_practice(g):
        ns, fltr = g.get("ns086"), g.get("fltr_ns")
        if not (isinstance(ns, list) and len(ns) > 0 and isinstance(fltr, list) and fltr is not ns and fltr == ns[:-1]):
            return (False, "請使用 ns086[:] 複製 fltr_ns，使用 fltr_ns.pop() 移除末位並印出兩者內容與長度！")
        entry = _last_cell(lambda e: "ns086" in e["assigned"] or "fltr_ns" in e["assigned"])
        if entry is None:
            return (False, "請使用 ns086[:] 複製副本，從副本 pop 末位並印出兩者內容與長度！")
        tree = entry["tree"]
        if (
            any(_is_full_slice_of(n, "ns086") for n in ast.walk(tree))
            and any(_is_method_call(n, "fltr_ns", "pop") for n in ast.walk(tree))
            and _has_call_name(tree, "len")
            and bool(_print_calls(tree))
        ):
            return (True, "ns086[:] 切片副本與 pop() 長度驗證正確！")
        return (False, "請使用 ns086[:] 複製副本，呼叫 fltr_ns.pop() 並用 len() 印出兩者長度！")

    def _check_8_6_4_challenge(g):
        src, alias, cp, sl = g.get("ref_src"), g.get("ref_alias"), g.get("ref_copy"), g.get("ref_slice")
        if not (
            isinstance(src, list)
            and alias is src
            and isinstance(cp, list)
            and cp == src
            and cp is not src
            and isinstance(sl, list)
            and sl == src
            and sl is not src
        ):
            return (False, "請建立 ref_src、ref_alias = ref_src、ref_copy = ref_src.copy()、ref_slice = ref_src[:]！")
        entry = _last_cell(
            lambda e: bool(e["assigned"] & {"ref_src", "ref_alias", "ref_copy", "ref_slice"})
        )
        if entry is None:
            return (False, "請分別輸出 ref_src is ref_alias、ref_src is ref_copy、ref_src is ref_slice！")
        tree = entry["tree"]
        if (
            any(_is_copy_call_of(n, "ref_src") for n in ast.walk(tree))
            and any(_is_full_slice_of(n, "ref_src") for n in ast.walk(tree))
            and _has_compare_pair(tree, "ref_src", "ref_alias", ast.Is)
            and _has_compare_pair(tree, "ref_src", "ref_copy", ast.Is)
            and _has_compare_pair(tree, "ref_src", "ref_slice", ast.Is)
            and bool(_print_calls(tree))
        ):
            return (True, "ref_alias、copy() 與 [:] 三重身分驗證完整！")
        return (False, "請分別輸出 ref_src is ref_alias、ref_src is ref_copy、ref_src is ref_slice 的布林值結果！")

    def _check_8_6_5_fill(g):
        indp, orgn = g.get("indp_tgs"), g.get("orgn_tgs")
        if not (orgn == ["python", "ai", "coding"] and indp == ["python", "ai", "coding", "apcs"] and indp is not orgn):
            return (False, "請在 8-6-5 填空題空格填入型態名稱 list！")
        if not has_ih:
            return (True, "使用 list(orgn_tgs) 建構式拷貝結果正確！")
        entry = _last_cell(lambda e: "indp_tgs" in e["assigned"] or "orgn_tgs" in e["assigned"])
        if entry is None:
            return (False, "請在 8-6-5 填空題完成並執行 list(orgn_tgs)！")
        if any(_is_list_call_of(n, "orgn_tgs") for n in ast.walk(entry["tree"])):
            return (True, "使用 list(orgn_tgs) 建構式拷貝成功！")
        return (False, "請在 8-6-5 填空題空格填入型態名稱 list！")

    def _check_8_6_5_practice(g):
        stock, ts = g.get("stock"), g.get("test_stock")
        if not (isinstance(stock, list) and len(stock) > 0 and isinstance(ts, list) and ts == [] and ts is not stock):
            return (False, "請建立獨立副本 test_stock 並清空，保留原始 stock！")
        entry = _last_cell(lambda e: "stock" in e["assigned"] or "test_stock" in e["assigned"])
        if entry is None:
            return (False, "請建立副本並清空 test_stock，輸出「原始長度」與「副本長度」！")
        tree = entry["tree"]
        has_copy = _has_independent_copy_of(tree, "stock")
        has_clear = any(_is_method_call(n, "test_stock", "clear") for n in ast.walk(tree)) or any(
            isinstance(n, ast.Assign)
            and any(_is_full_slice_of(t, "test_stock") for t in n.targets)
            and isinstance(n.value, ast.List)
            and len(n.value.elts) == 0
            for n in ast.walk(tree)
        )
        prints = _print_calls(tree)
        has_orig_lbl = any(_expr_contains_str(p, "原始長度") for p in prints)
        has_copy_lbl = any(_expr_contains_str(p, "副本長度") for p in prints)
        if has_copy and has_clear and has_orig_lbl and has_copy_lbl:
            return (True, "副本清空與原庫存長度保留輸出正確！")
        return (False, "請建立副本並清空（clear() 或 [:] = []），輸出「原始長度」與「副本長度」！")

    def _check_8_6_5_challenge(g):
        base, work = g.get("base_points"), g.get("working_points")
        if not (
            isinstance(base, list)
            and isinstance(work, list)
            and work is not base
            and all(_is_num(v) for v in base)
            and all(_is_num(v) for v in work)
            and _safe_sum(base) == 60
            and _safe_sum(work) == 160
            and 100 in work
        ):
            return (False, "請在安全副本 working_points 中加入 100，驗證原串列 base_points 總和仍為 60、新串列總和為 160！")
        entry = _last_cell(lambda e: "base_points" in e["assigned"] or "working_points" in e["assigned"])
        if entry is None:
            return (False, "請在安全副本中加 100 分並用 sum() 驗證原串列總和保持 60！")
        tree = entry["tree"]
        has_copy = _has_independent_copy_of(tree, "base_points")
        has_add_100 = False
        for n in ast.walk(tree):
            if _is_method_call(n, "working_points", "append") and any(_is_const_num(a, 100) for a in n.args):
                has_add_100 = True
            elif _is_method_call(n, "working_points", "insert") and len(n.args) >= 2 and _is_const_num(n.args[1], 100):
                has_add_100 = True
            elif _is_method_call(n, "working_points", "extend") and n.args and isinstance(n.args[0], (ast.List, ast.Tuple)):
                if any(_is_const_num(elt, 100) for elt in n.args[0].elts):
                    has_add_100 = True
            elif (
                isinstance(n, ast.AugAssign)
                and _is_name(n.target, "working_points")
                and isinstance(n.op, ast.Add)
                and isinstance(n.value, ast.List)
                and any(_is_const_num(elt, 100) for elt in n.value.elts)
            ):
                has_add_100 = True
        if has_copy and has_add_100 and _has_call_name(tree, "sum") and bool(_print_calls(tree)):
            return (True, "安全副本資料防護與總和比對正確！")
        return (False, "請建立獨立副本 working_points，加入 100 分並使用 sum() 輸出比對！")

    def _demo_check(names, value_check, ok_msg, fail_msg):
        if value_check(env):
            return (True, ok_msg)
        return (False, fail_msg)

    def _chk_861_demo(g):
        return _demo_check(
            ("demo_osc", "demo_bsc"),
            lambda e: (
                e.get("demo_osc") == [100, 85, 78]
                and e.get("demo_bsc") is e.get("demo_osc")
            ),
            "範例 8-6-1 已執行！",
            "請先執行 8-6-1 的範例儲存格（▶ 播放鍵）。",
        )

    def _chk_862_demo(g):
        return _demo_check(
            ("demo_x086", "demo_y086", "demo_z"),
            lambda e: (
                e.get("demo_x086") == [1, 2, 3]
                and e.get("demo_y086") is e.get("demo_x086")
                and e.get("demo_z") == [1, 2, 3]
                and e.get("demo_z") is not e.get("demo_x086")
            ),
            "範例 8-6-2 已執行！",
            "請先執行 8-6-2 的範例儲存格（▶ 播放鍵）。",
        )

    def _chk_863_demo(g):
        return _demo_check(
            ("demo_mdt", "demo_wcpy"),
            lambda e: (
                e.get("demo_mdt") == [100, 200, 300]
                and e.get("demo_wcpy") == [999, 200, 300, 400]
                and e.get("demo_wcpy") is not e.get("demo_mdt")
            ),
            "範例 8-6-3 已執行！",
            "請先執行 8-6-3 的範例儲存格（▶ 播放鍵）。",
        )

    def _chk_864_demo(g):
        return _demo_check(
            ("demo_rawdt", "demo_cpddt"),
            lambda e: (
                e.get("demo_rawdt") == ["alpha", "beta", "gamma"]
                and e.get("demo_cpddt") == ["gamma", "beta", "alpha"]
                and e.get("demo_cpddt") is not e.get("demo_rawdt")
            ),
            "範例 8-6-4 已執行！",
            "請先執行 8-6-4 的範例儲存格（▶ 播放鍵）。",
        )

    def _chk_865_demo(g):
        return _demo_check(
            ("demo_db", "demo_sdspl"),
            lambda e: (
                e.get("demo_db") == [88, 95, 72, 60, 99]
                and e.get("demo_sdspl") == []
                and e.get("demo_sdspl") is not e.get("demo_db")
            ),
            "範例 8-6-5 已執行！",
            "請先執行 8-6-5 的範例儲存格（▶ 播放鍵）。",
        )

    test_cases = [
        # ----------------------------------------------------------------------
        # 8-6-1 變數賦值的大陷阱：b = a 只是共用同一張標籤 (共 20 分)
        # ----------------------------------------------------------------------
        ("8-6-1", "範例題", "執行 b = a 共用參照副作用範例", 5, ("demo_osc", "demo_bsc"), _chk_861_demo),
        ("8-6-1", "填空題", "串列參照賦值共用 (shrd_crt = crt)", 5, ("crt", "shrd_crt"), _check_8_6_1_fill),
        ("8-6-1", "練習題", "別名共用污染首尾修改印出 orig_list (alias_list = orig_list 修改輸出)", 5, ("orig_list", "alias_list"), _check_8_6_1_practice),
        ("8-6-1", "挑戰題", "被污染的遊戲存檔情境模擬 (backup = player_stats)", 5, ("player_stats", "backup"), _check_8_6_1_challenge),

        # ----------------------------------------------------------------------
        # 8-6-2 身分證驗證：id() 函式與 is 運算子 (共 20 分)
        # ----------------------------------------------------------------------
        ("8-6-2", "範例題", "執行 id() 與 is 身分檢驗範例", 5, ("demo_x086", "demo_y086", "demo_z"), _chk_862_demo),
        ("8-6-2", "填空題", "is 運算子與 == 運算子身分對決填空", 5, ("list1", "list2", "list3"), _check_8_6_2_fill),
        ("8-6-2", "練習題", "同一物件性判定印出 (p is q 為 True, p is r086 為 False)", 5, ("p", "q", "r086"), _check_8_6_2_practice),
        ("8-6-2", "挑戰題", "別名與獨立拷貝三變數檢驗 (alias is True, clone is False)", 5, ("items", "alias", "clone"), _check_8_6_2_challenge),

        # ----------------------------------------------------------------------
        # 8-6-3 製作真正的獨立副本：copy() 方法 (共 20 分)
        # ----------------------------------------------------------------------
        ("8-6-3", "範例題", "執行 copy() 獨立副本範例", 5, ("demo_mdt", "demo_wcpy"), _chk_863_demo),
        ("8-6-3", "填空題", "呼叫 copy() 方法建立獨立副本 (safe_cart)", 5, ("safe_cart", "orgn_crt"), _check_8_6_3_fill),
        ("8-6-3", "練習題", "獨立副本調分輸出 (sc086.copy() 加分獨立不連動)", 5, ("sc086", "crvd_sc"), _check_8_6_3_practice),
        ("8-6-3", "挑戰題", "商品調價模擬器 (promo_prices = original_prices.copy())", 5, ("original_prices", "promo_prices"), _check_8_6_3_challenge),

        # ----------------------------------------------------------------------
        # 8-6-4 切片複製經典技法：b = a[:] (共 20 分)
        # ----------------------------------------------------------------------
        ("8-6-4", "範例題", "執行 a[:] 切片拷貝範例", 5, ("demo_rawdt", "demo_cpddt"), _chk_864_demo),
        ("8-6-4", "填空題", "全範圍切片複製語法 words[:]", 5, ("new_words", "words"), _check_8_6_4_fill),
        ("8-6-4", "練習題", "切片複製獨立性與 pop 移除印出長度", 5, ("ns086", "fltr_ns"), _check_8_6_4_practice),
        ("8-6-4", "挑戰題", "參照、copy() 與 [:] 三重同一性驗證", 5, ("ref_src", "ref_alias", "ref_copy", "ref_slice"), _check_8_6_4_challenge),

        # ----------------------------------------------------------------------
        # 8-6-5 淺拷貝（Shallow Copy）的核心本質與防禦實踐 (共 20 分)
        # ----------------------------------------------------------------------
        ("8-6-5", "範例題", "執行拷貝防禦實踐範例", 5, ("demo_db", "demo_sdspl"), _chk_865_demo),
        ("8-6-5", "填空題", "list() 型態建構函式淺拷貝 (indp_tgs)", 5, ("indp_tgs", "orgn_tgs"), _check_8_6_5_fill),
        ("8-6-5", "練習題", "副本清空測試 (test_stock.clear() 原始長度不受影響)", 5, ("stock", "test_stock"), _check_8_6_5_practice),
        ("8-6-5", "挑戰題", "模擬資料防護系統 (加獎勵積分 100 原總和保持 60)", 5, ("base_points", "working_points"), _check_8_6_5_challenge),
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
        badge = '🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通串列參照共用、id() 記憶體門牌、is 與 == 對決、copy() 與 [:] 淺拷貝，防禦工程宗師！'
    elif total_score >= 80:
        badge = '🥈 卓越冒險者（銀牌徽章 🥈）—— 表現優異，串列參照大陷阱與獨立副本原理掌握精準！'
    elif total_score >= 60:
        badge = '🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目微調 is 運算子與 copy() 呼叫！'
    else:
        badge = '🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 8-6：串列參照與淺拷貝 —— 自動評分報告")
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
        "unit": "8-6",
        "unit_title": "串列參照與淺拷貝",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_8_6.py",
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
auto_grade_unit_8_6()

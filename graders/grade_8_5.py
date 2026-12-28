# ==============================================================================
# 🧪 《PythAPCS123》單元 8-5：串列走訪模式與成員存在性 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_8_5.py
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
NOTEBOOK_FILE = "PythAPCS123_8-5_list_traversal_and_membership.ipynb"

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


def auto_grade_unit_8_5(env=None):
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
        elif isinstance(target, ast.Tuple) or isinstance(target, ast.List):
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

    def _is_range_len_of(node, var_name):
        if not (isinstance(node, ast.Call) and _is_name(node.func, "range")):
            return False
        args = node.args
        if len(args) == 1:
            len_arg = args[0]
        elif len(args) in (2, 3) and _is_const_num(args[0], 0):
            len_arg = args[1]
            if len(args) == 3 and not _is_const_num(args[2], 1):
                return False
        else:
            return False
        return (
            isinstance(len_arg, ast.Call)
            and _is_name(len_arg.func, "len")
            and len(len_arg.args) == 1
            and _is_name(len_arg.args[0], var_name)
        )

    def _is_enumerate_of(node, var_name, require_start_1=False):
        if not (isinstance(node, ast.Call) and _is_name(node.func, "enumerate")):
            return False
        if not node.args or not _is_name(node.args[0], var_name):
            return False
        if not require_start_1:
            return True
        if len(node.args) >= 2 and _is_const_num(node.args[1], 1):
            return True
        for kw in node.keywords:
            if kw.arg == "start" and _is_const_num(kw.value, 1):
                return True
        return False

    def _for_iterates_var(tree, var_name):
        matched = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.For):
                continue
            it = node.iter
            if _is_name(it, var_name) or _is_range_len_of(it, var_name) or _is_enumerate_of(it, var_name):
                matched.append(node)
        return matched

    def _print_calls(tree):
        return [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call) and _is_name(node.func, "print")
        ]

    def _expr_contains_str(node, text):
        return any(
            isinstance(sub, ast.Constant) and isinstance(sub.value, str) and text in sub.value
            for sub in ast.walk(node)
        )

    def _node_has_free_name(node, name):
        """檢查 AST 子樹中是否出現獨立的 Name(id=name)（排除僅作為 Subscript 索引的情況）。"""
        if _is_name(node, name):
            return True
        if isinstance(node, ast.Subscript):
            return _node_has_free_name(node.value, name)
        for child in ast.iter_child_nodes(node):
            if _node_has_free_name(child, name):
                return True
        return False

    def _has_compare(tree, pred):
        for node in ast.walk(tree):
            if isinstance(node, ast.Compare):
                operands = [node.left] + node.comparators
                for idx, op in enumerate(node.ops):
                    if pred(operands[idx], op, operands[idx + 1]):
                        return True
        return False

    def _has_cmp_num(tree, threshold):
        def pred(left, op, right):
            if isinstance(op, ast.GtE) and _is_const_num(right, threshold):
                return True
            if isinstance(op, ast.LtE) and _is_const_num(left, threshold):
                return True
            if isinstance(op, ast.Gt) and _is_const_num(right, threshold - 1):
                return True
            if isinstance(op, ast.Lt) and _is_const_num(left, threshold - 1):
                return True
            return False
        return _has_compare(tree, pred)

    def _has_strict_gt_num(tree, threshold):
        def pred(left, op, right):
            return (
                (isinstance(op, ast.Gt) and _is_const_num(right, threshold))
                or (isinstance(op, ast.Lt) and _is_const_num(left, threshold))
            )
        return _has_compare(tree, pred)

    def _has_membership(tree, container_name, elem_name=None, allow_not_in=True):
        ops = (ast.In, ast.NotIn) if allow_not_in else (ast.In,)
        def pred(left, op, right):
            if not isinstance(op, ops):
                return False
            if not _is_name(right, container_name):
                return False
            if elem_name is None:
                return True
            return _is_name(left, elem_name)
        return _has_compare(tree, pred)

    def _has_index_call(tree, container_name, arg_name=None):
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "index"
                and _is_name(node.func.value, container_name)
                and len(node.args) >= 1
            ):
                if arg_name is None or _is_name(node.args[0], arg_name):
                    return True
        return False

    def _is_subscript_of(node, var_name):
        return isinstance(node, ast.Subscript) and _is_name(node.value, var_name)

    def _has_plus_one(tree):
        for node in ast.walk(tree):
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
                if _is_const_num(node.right, 1) or _is_const_num(node.left, 1):
                    return True
            if isinstance(node, ast.AugAssign) and isinstance(node.op, ast.Add):
                if _is_const_num(node.value, 1):
                    return True
        return False

    def _has_minus_num(tree, val):
        for node in ast.walk(tree):
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Sub):
                if _is_const_num(node.right, val):
                    return True
        return False

    def _is_mod2_eq0(tree):
        def _is_mod2(expr):
            return isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Mod) and _is_const_num(expr.right, 2)
        def pred(left, op, right):
            if not isinstance(op, ast.Eq):
                return False
            return (_is_mod2(left) and _is_const_num(right, 0)) or (_is_const_num(left, 0) and _is_mod2(right))
        return _has_compare(tree, pred)

    def _has_discount_90(node):
        if isinstance(node, ast.AugAssign) and isinstance(node.op, ast.Mult) and _is_const_num(node.value, 0.9):
            return True
        for sub in ast.walk(node):
            if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.Mult):
                if _is_const_num(sub.left, 0.9) or _is_const_num(sub.right, 0.9):
                    return True
                for side in (sub.left, sub.right):
                    if isinstance(side, ast.BinOp) and isinstance(side.op, ast.Div):
                        if (_is_const_num(side.left, 9) and _is_const_num(side.right, 10)) or (
                            _is_const_num(side.left, 90) and _is_const_num(side.right, 100)
                        ):
                            return True
            if isinstance(sub, ast.BinOp) and isinstance(sub.op, (ast.FloorDiv, ast.Div)):
                if isinstance(sub.left, ast.BinOp) and isinstance(sub.left.op, ast.Mult):
                    if _is_const_num(sub.right, 10) and (
                        _is_const_num(sub.left.left, 9) or _is_const_num(sub.left.right, 9)
                    ):
                        return True
                    if _is_const_num(sub.right, 100) and (
                        _is_const_num(sub.left.left, 90) or _is_const_num(sub.left.right, 90)
                    ):
                        return True
        return False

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

    def _check_8_5_1_fill(g):
        if type(g.get("pss_cnt085")) is not int or g.get("pss_cnt085") != 4:
            return (False, "請在 8-5-1 填空題填入 in 與累加數值 1，執行後 pss_cnt085 應為 4！")
        if not has_ih:
            if g.get("ns") == [55, 72, 88, 43, 60, 95, 30]:
                return (True, "直接元素走訪統計及格人數結果正確！")
            return (False, "請確認 ns 為 [55, 72, 88, 43, 60, 95, 30] 且 pss_cnt085 為 4！")
        entry = _last_cell(lambda e: "pss_cnt085" in e["assigned"] or ("ns" in e["names"] and "pss_cnt085" in e["names"]))
        if entry is None:
            return (False, "請在 8-5-1 填空題完成並執行 for ... in ns 與 pss_cnt085 累加！")
        tree = entry["tree"]
        has_for_ns = any(
            isinstance(n, ast.For) and _is_name(n.iter, "ns")
            for n in ast.walk(tree)
        )
        has_inc = False
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.AugAssign)
                and _is_name(node.target, "pss_cnt085")
                and isinstance(node.op, ast.Add)
                and _is_const_num(node.value, 1)
            ):
                has_inc = True
            elif isinstance(node, ast.Assign) and any(_is_name(t, "pss_cnt085") for t in node.targets):
                val = node.value
                if isinstance(val, ast.BinOp) and isinstance(val.op, ast.Add):
                    if (_is_name(val.left, "pss_cnt085") and _is_const_num(val.right, 1)) or (
                        _is_const_num(val.left, 1) and _is_name(val.right, "pss_cnt085")
                    ):
                        has_inc = True
        if has_for_ns and has_inc:
            return (True, "直接元素走訪 for num in ns 與 pss_cnt085 累加正確！")
        return (False, "請在 8-5-1 填空題填入 in 與累加數值 1！")

    def _check_8_5_1_practice(g):
        names_val = g.get("names")
        if not (isinstance(names_val, list) and len(names_val) > 0):
            return (False, "請設定非空串列 names，並走訪為每個人印出 Hello, <名字>!！")
        entry = _last_cell(lambda e: "names" in e["assigned"] or bool(_for_iterates_var(e["tree"], "names")))
        if entry is None:
            return (False, "請走訪 names 串列，為每個人印出 Hello, <名字>!！")
        loops = _for_iterates_var(entry["tree"], "names")
        has_hello_print = any(
            _expr_contains_str(p, "Hello,")
            for lp in loops
            for p in _print_calls(lp)
        )
        if loops and has_hello_print:
            return (True, "姓名串列走訪與問候語格式印出正確！")
        return (False, "請走訪 names 串列，為每個人印出 Hello, <名字>!！")

    def _check_8_5_1_challenge(g):
        steps_val = g.get("daily_steps")
        if not (isinstance(steps_val, list) and len(steps_val) > 0):
            return (False, "請設定非空串列 daily_steps，統計 >= 10000 步的達標天數並印出！")
        entry = _last_cell(lambda e: "daily_steps" in e["assigned"] or bool(_for_iterates_var(e["tree"], "daily_steps")))
        if entry is None:
            return (False, "請走訪 daily_steps 串列，統計 >= 10000 步的達標天數並印出！")
        tree = entry["tree"]
        loops = _for_iterates_var(tree, "daily_steps")
        has_threshold = _has_cmp_num(tree, 10000)
        has_stat_or_print = bool(_print_calls(tree)) or _has_plus_one(tree) or any(
            isinstance(n, ast.AugAssign) and isinstance(n.op, ast.Add) for n in ast.walk(tree)
        )
        if loops and has_threshold and has_stat_or_print:
            return (True, "步數串列走訪與 >= 10000 條件達標天數統計正確！")
        return (False, "請走訪 daily_steps 串列，統計 >= 10000 步的達標天數並印出！")

    def _check_8_5_2_fill(g):
        if g.get("ns085") != [12, 7, 0, 25, 33, 8]:
            return (False, "請在 8-5-2 填空題填入 len 與索引 i，執行後 ns085 應為 [12, 7, 0, 25, 33, 8]！")
        if not has_ih:
            return (True, "ns085 負數轉正數就地更新結果正確！")
        entry = _last_cell(lambda e: "ns085" in e["assigned"] or any(_is_range_len_of(n.iter, "ns085") for n in _for_iterates_var(e["tree"], "ns085")))
        if entry is None:
            return (False, "請在 8-5-2 填空題完成並執行 range(len(ns085)) 與就地負轉正！")
        loops = [n for n in _for_iterates_var(entry["tree"], "ns085") if _is_range_len_of(n.iter, "ns085")]
        has_inplace = False
        for lp in loops:
            for node in ast.walk(lp):
                if isinstance(node, ast.Assign) and any(_is_subscript_of(t, "ns085") for t in node.targets):
                    val = node.value
                    if isinstance(val, ast.UnaryOp) and isinstance(val.op, ast.USub) and _is_subscript_of(val.operand, "ns085"):
                        has_inplace = True
                    elif isinstance(val, ast.Call) and _is_name(val.func, "abs") and val.args and _is_subscript_of(val.args[0], "ns085"):
                        has_inplace = True
                    elif isinstance(val, ast.BinOp) and isinstance(val.op, ast.Mult):
                        if (
                            (_is_subscript_of(val.left, "ns085") and _is_const_num(val.right, -1))
                            or (_is_const_num(val.left, -1) and _is_subscript_of(val.right, "ns085"))
                        ):
                            has_inplace = True
                elif isinstance(node, ast.AugAssign) and _is_subscript_of(node.target, "ns085"):
                    if isinstance(node.op, ast.Mult) and _is_const_num(node.value, -1):
                        has_inplace = True
        if loops and has_inplace:
            return (True, "range(len(ns085)) 索引走訪與就地負轉正更新正確！")
        return (False, "請在 8-5-2 填空題空格填入 len 與索引 i！")

    def _check_8_5_2_practice(g):
        vals = g.get("values")
        if not (
            isinstance(vals, list)
            and len(vals) > 0
            and vals not in ([1, 2, 3, 4, 5], [10, -3, 0])
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 for v in vals)
        ):
            return (False, "請使用 range(len(values)) 將每個數就地替換為平方（更新後元素皆 >= 0）並印出！")
        entry = _last_cell(lambda e: "values" in e["assigned"] or any(_is_range_len_of(n.iter, "values") for n in _for_iterates_var(e["tree"], "values")))
        if entry is None:
            return (False, "請使用 range(len(values)) 將每個數就地替換為平方並印出！")
        loops = [n for n in _for_iterates_var(entry["tree"], "values") if _is_range_len_of(n.iter, "values")]
        has_square = False
        for lp in loops:
            for node in ast.walk(lp):
                if isinstance(node, ast.Assign) and any(_is_subscript_of(t, "values") for t in node.targets):
                    val = node.value
                    if isinstance(val, ast.BinOp) and isinstance(val.op, ast.Pow) and _is_const_num(val.right, 2):
                        has_square = True
                    elif (
                        isinstance(val, ast.BinOp)
                        and isinstance(val.op, ast.Mult)
                        and _is_subscript_of(val.left, "values")
                        and _is_subscript_of(val.right, "values")
                    ):
                        has_square = True
                    elif (
                        isinstance(val, ast.Call)
                        and _is_name(val.func, "pow")
                        and len(val.args) == 2
                        and _is_const_num(val.args[1], 2)
                    ):
                        has_square = True
                elif isinstance(node, ast.AugAssign) and _is_subscript_of(node.target, "values"):
                    if isinstance(node.op, ast.Pow) and _is_const_num(node.value, 2):
                        has_square = True
                    elif isinstance(node.op, ast.Mult) and _is_subscript_of(node.value, "values"):
                        has_square = True
        if loops and has_square:
            return (True, "平方就地替換與完整串列輸出正確！")
        return (False, "請使用 range(len(values)) 將每個數就地替換為平方並印出！")

    def _check_8_5_2_challenge(g):
        prices_val = g.get("prices")
        if not (isinstance(prices_val, list) and len(prices_val) > 0):
            return (False, "請設定非空串列 prices，使用索引走訪法將 >= 1000 的價格打 9 折並輸出！")
        entry = _last_cell(lambda e: "prices" in e["assigned"] or any(_is_range_len_of(n.iter, "prices") for n in _for_iterates_var(e["tree"], "prices")))
        if entry is None:
            return (False, "請使用索引走訪法，將 >= 1000 的價格替換為 9 折並輸出！")
        tree = entry["tree"]
        loops = [n for n in _for_iterates_var(tree, "prices") if _is_range_len_of(n.iter, "prices")]
        has_update = False
        has_disc = False
        for lp in loops:
            for node in ast.walk(lp):
                if isinstance(node, ast.Assign) and any(_is_subscript_of(t, "prices") for t in node.targets):
                    has_update = True
                    if _has_discount_90(node.value):
                        has_disc = True
                elif isinstance(node, ast.AugAssign) and _is_subscript_of(node.target, "prices"):
                    has_update = True
                    if _has_discount_90(node):
                        has_disc = True
        if loops and has_update and _has_cmp_num(tree, 1000) and has_disc:
            return (True, "滿千折扣判斷與索引就地更新正確！")
        return (False, "請使用索引走訪法，將 >= 1000 的價格替換為 9 折並輸出！")

    def _check_8_5_3_fill(g):
        if not isinstance(g.get("num_lst"), list):
            return (False, "請在 8-5-3 填空題空格填入 0 與索引變數 i！")
        entry = _last_cell(lambda e: "num_lst" in e["assigned"] or any(_is_range_len_of(n.iter, "num_lst") for n in _for_iterates_var(e["tree"], "num_lst")))
        if entry is None:
            return (False, "請在 8-5-3 填空題空格填入 0 與索引變數 i！")
        tree = entry["tree"]
        loops = [
            n for n in _for_iterates_var(tree, "num_lst")
            if _is_range_len_of(n.iter, "num_lst") and isinstance(n.target, ast.Name)
        ]
        if not loops or not _is_mod2_eq0(tree):
            return (False, "請在 8-5-3 填空題空格填入 0 與索引變數 i！")
        has_idx_print = False
        for lp in loops:
            idx_name = lp.target.id
            for p in _print_calls(lp):
                if any(_node_has_free_name(arg, idx_name) for arg in p.args):
                    has_idx_print = True
                    break
        if has_idx_print:
            return (True, "偶數判定與雙軌位置顯示完全正確！")
        return (False, "請在 8-5-3 填空題的 print 中確實輸出迴圈索引變數！")

    def _check_8_5_3_practice(g):
        temps_val = g.get("temps")
        if not (isinstance(temps_val, list) and len(temps_val) > 0):
            return (False, "請設定非空串列 temps，並使用迴圈依序印出「第 X 天氣溫為 Y 度」！")
        entry = _last_cell(lambda e: "temps" in e["assigned"] or bool(_for_iterates_var(e["tree"], "temps")))
        if entry is None:
            return (False, "請使用迴圈走訪依序印出「第 X 天氣溫為 Y 度」（天數由 1 起算）！")
        tree = entry["tree"]
        loops = _for_iterates_var(tree, "temps")
        has_day_print = any(
            _expr_contains_str(p, "第")
            and _expr_contains_str(p, "天氣溫為")
            and _expr_contains_str(p, "度")
            for lp in loops
            for p in _print_calls(lp)
        )
        has_one_based = _has_plus_one(tree) or any(_is_enumerate_of(lp.iter, "temps", require_start_1=True) for lp in loops)
        if loops and has_day_print and has_one_based:
            return (True, "天數 (由 1 起算) 與氣溫雙軌格式印出正確！")
        return (False, "請使用迴圈走訪依序印出「第 X 天氣溫為 Y 度」（天數由 1 起算）！")

    def _check_8_5_3_challenge(g):
        weights_val = g.get("weights")
        if not (isinstance(weights_val, list) and len(weights_val) > 0):
            return (False, "請設定非空串列 weights，找出 > 50 的箱號（由 1 起算）與超重公斤數（weight-50）並印出！")
        entry = _last_cell(lambda e: "weights" in e["assigned"] or bool(_for_iterates_var(e["tree"], "weights")))
        if entry is None:
            return (False, "請走訪找出 > 50 的箱號（索引+1）與超重數（weight-50）並印出！")
        tree = entry["tree"]
        loops = _for_iterates_var(tree, "weights")
        has_one_based = _has_plus_one(tree) or any(_is_enumerate_of(lp.iter, "weights", require_start_1=True) for lp in loops)
        has_print = any(_print_calls(lp) for lp in loops)
        if loops and _has_strict_gt_num(tree, 50) and _has_minus_num(tree, 50) and has_one_based and has_print:
            return (True, "超重貨物判定與箱號 (由 1 起算) 輸出正確！")
        return (False, "請走訪找出 > 50 的箱號（索引+1）與超重數（weight-50）並印出！")

    def _check_8_5_4_fill(g):
        if not (isinstance(g.get("blacklist"), list) and isinstance(g.get("filename"), str)):
            return (False, "請在 8-5-4 填空題填入成員運算子 in！")
        entry = _last_cell(
            lambda e: "blacklist" in e["assigned"]
            or "filename" in e["assigned"]
            or _has_membership(e["tree"], "blacklist", "filename", allow_not_in=False)
        )
        if entry is not None and _has_membership(entry["tree"], "blacklist", "filename", allow_not_in=False):
            return (True, "使用 in 運算子進行黑名單檔案查詢正確！")
        return (False, "請在 8-5-4 填空題填入成員運算子 in！")

    def _check_8_5_4_practice(g):
        if not (isinstance(g.get("rgst_usrs"), list) and isinstance(g.get("new_user"), str)):
            return (False, "請判斷 new_user 是否在 rgst_usrs 中，輸出已被使用或可用！")
        entry = _last_cell(
            lambda e: "rgst_usrs" in e["assigned"]
            or "new_user" in e["assigned"]
            or _has_membership(e["tree"], "rgst_usrs", "new_user", allow_not_in=True)
        )
        if entry is None:
            return (False, "請判斷 new_user 是否在 rgst_usrs 中，輸出已被使用或可用！")
        prints = _print_calls(entry["tree"])
        has_used = any(_expr_contains_str(p, "帳號已被使用") for p in prints)
        has_ok = any(_expr_contains_str(p, "帳號可用") for p in prints)
        if _has_membership(entry["tree"], "rgst_usrs", "new_user", allow_not_in=True) and has_used and has_ok:
            return (True, "帳號重複存在性查詢分支輸出正確！")
        return (False, "請判斷 new_user 是否在 rgst_usrs 中，同時寫出「帳號已被使用」與「帳號可用」分支！")

    def _check_8_5_4_challenge(g):
        if not isinstance(g.get("cart"), list):
            return (False, "請檢查商品是否已在 cart 購物車中，若在提示重複，不在則 cart.append() 加入！")
        entry = _last_cell(
            lambda e: "cart" in e["assigned"]
            or _has_membership(e["tree"], "cart", allow_not_in=True)
        )
        if entry is None:
            return (False, "請檢查商品是否已在購物車中，若在提示重複，不在則 append 加入！")
        has_append = any(
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr == "append"
            and _is_name(n.func.value, "cart")
            for n in ast.walk(entry["tree"])
        )
        if _has_membership(entry["tree"], "cart", allow_not_in=True) and has_append:
            return (True, "購物車防重複檢驗與 append 加入邏輯正確！")
        return (False, "請檢查商品是否已在購物車中，若在提示重複，不在則 append 加入！")

    def _check_8_5_5_fill(g):
        if not (isinstance(g.get("q085"), list) and "tg085" in g):
            return (False, "請在 8-5-5 填空題空格填入 in 與方法名稱 index！")
        entry = _last_cell(
            lambda e: "q085" in e["assigned"]
            or "tg085" in e["assigned"]
            or _has_membership(e["tree"], "q085", "tg085", allow_not_in=True)
        )
        if entry is not None and _has_membership(entry["tree"], "q085", "tg085", allow_not_in=True) and _has_index_call(entry["tree"], "q085", "tg085"):
            return (True, "先 in 把關後呼叫 q085.index(tg085) 安全查詢成功！")
        return (False, "請在 8-5-5 填空題空格填入 in 與方法名稱 index！")

    def _check_8_5_5_practice(g):
        if not (isinstance(g.get("ns2"), list) and "tg4" in g):
            return (False, "請以安全查詢樣板查詢 tg4 在 ns2 中的索引，輸出目標位於索引或查無此數值！")
        entry = _last_cell(
            lambda e: "ns2" in e["assigned"]
            or "tg4" in e["assigned"]
            or _has_membership(e["tree"], "ns2", "tg4", allow_not_in=True)
        )
        if entry is None:
            return (False, "請以安全查詢樣板查詢 tg4 在 ns2 中的索引，輸出目標位於索引或查無此數值！")
        prints = _print_calls(entry["tree"])
        has_found = any(_expr_contains_str(p, "目標位於索引") for p in prints)
        has_missing = any(_expr_contains_str(p, "查無此數值") for p in prints)
        if (
            _has_membership(entry["tree"], "ns2", "tg4", allow_not_in=True)
            and _has_index_call(entry["tree"], "ns2", "tg4")
            and has_found
            and has_missing
        ):
            return (True, "安全定位索引與查無數值分支輸出正確！")
        return (False, "請以安全查詢樣板查詢 tg4 在 ns2 中的索引，輸出「目標位於索引」或「查無此數值」！")

    def _check_8_5_5_challenge(g):
        runners_val = g.get("runners")
        if not (isinstance(runners_val, list) and len(runners_val) > 0):
            return (False, "請設定非空串列 runners，安全查詢選手名次（index + 1）否則輸出查無紀錄！")
        entry = _last_cell(
            lambda e: "runners" in e["assigned"]
            or _has_membership(e["tree"], "runners", allow_not_in=True)
        )
        if entry is None:
            return (False, "請安全查詢選手是否在 runners 名單中，在則輸出名次（index+1）否則輸出查無紀錄！")
        tree = entry["tree"]
        if (
            _has_membership(tree, "runners", allow_not_in=True)
            and _has_index_call(tree, "runners")
            and _has_plus_one(tree)
            and bool(_print_calls(tree))
        ):
            return (True, "選手名次安全定位與查無紀錄邏輯正確！")
        return (False, "請安全查詢選手是否在 runners 名單中，在則輸出名次（index+1）否則輸出查無紀錄！")

    def _demo_check(names, value_check, ok_msg, fail_msg):
        if value_check(env):
            return (True, ok_msg)
        return (False, fail_msg)

    def _chk_851_demo(g):
        return _demo_check(
            ("demo_frts", "demo_sc085", "demo_t085"),
            lambda e: (
                e.get("demo_frts") == ["蘋果", "香蕉", "奇異果", "芒果"]
                and e.get("demo_sc085") == [85, 92, 78, 90, 88]
                and e.get("demo_t085") == 433
            ),
            "範例 8-5-1 已執行！",
            "請先執行 8-5-1 的範例儲存格（▶ 播放鍵）。",
        )

    def _chk_852_demo(g):
        return _demo_check(
            ("demo_sc4",),
            lambda e: e.get("demo_sc4") == [83, 90, 100, 59, 67],
            "範例 8-5-2 已執行！",
            "請先執行 8-5-2 的範例儲存格（▶ 播放鍵）。",
        )

    def _chk_853_demo(g):
        return _demo_check(
            ("demo_plr", "demo_sc5"),
            lambda e: (
                e.get("demo_plr") == ["櫻木", "流川", "赤木", "宮城", "三井"]
                and e.get("demo_sc5") == [65, 82, 94, 88, 91]
            ),
            "範例 8-5-3 已執行！",
            "請先執行 8-5-3 的範例儲存格（▶ 播放鍵）。",
        )

    def _chk_854_demo(g):
        return _demo_check(
            ("demo_vmmbr", "demo_user1", "demo_user2"),
            lambda e: (
                e.get("demo_vmmbr") == ["Alice", "Bob", "Charlie", "David"]
                and e.get("demo_user1") == "Charlie"
                and e.get("demo_user2") == "Eve"
            ),
            "範例 8-5-4 已執行！",
            "請先執行 8-5-4 的範例儲存格（▶ 播放鍵）。",
        )

    def _chk_855_demo(g):
        return _demo_check(
            ("demo_clrs", "demo_fyllw", "demo_tg085"),
            lambda e: (
                e.get("demo_clrs") == ["紅色", "藍色", "黃色", "綠色", "黃色"]
                and e.get("demo_fyllw") == 2
                and e.get("demo_tg085") == "紫色"
            ),
            "範例 8-5-5 已執行！",
            "請先執行 8-5-5 的範例儲存格（▶ 播放鍵）。",
        )

    test_cases = [
        # ----------------------------------------------------------------------
        # 8-5-1 直接元素走訪：for item in my_list: (共 20 分)
        # ----------------------------------------------------------------------
        ("8-5-1", "範例題", "執行 for ... in 直接走訪範例", 5, ("demo_frts", "demo_sc085", "demo_t085"), _chk_851_demo),
        ("8-5-1", "填空題", "直接元素走訪統計及格人數 (for num in ns)", 5, ("pss_cnt085", "ns"), _check_8_5_1_fill),
        ("8-5-1", "練習題", "問候語依序走訪輸出 (Hello, <名字>!)", 5, ("names",), _check_8_5_1_practice),
        ("8-5-1", "挑戰題", "一週步數資料走訪統計達標天數 (>= 10000 步)", 5, ("daily_steps",), _check_8_5_1_challenge),

        # ----------------------------------------------------------------------
        # 8-5-2 索引走訪與元素更新：for i in range(len(my_list)): (共 20 分)
        # ----------------------------------------------------------------------
        ("8-5-2", "範例題", "執行 range(len(a)) 就地更新範例", 5, ("demo_sc4",), _chk_852_demo),
        ("8-5-2", "填空題", "索引走訪負數轉正數 (range(len(ns085)) 與 -ns085[i])", 5, ("ns085",), _check_8_5_2_fill),
        ("8-5-2", "練習題", "整數串列平方就地更新 (values[i] = values[i] ** 2)", 5, ("values",), _check_8_5_2_practice),
        ("8-5-2", "挑戰題", "週年慶折扣活動 (滿千九折 price * 9 // 10 就地更新)", 5, ("prices",), _check_8_5_2_challenge),

        # ----------------------------------------------------------------------
        # 8-5-3 雙軌資訊走訪：同時掌握索引與數值 (共 20 分)
        # ----------------------------------------------------------------------
        ("8-5-3", "範例題", "執行同時輸出索引與數值範例", 5, ("demo_plr", "demo_sc5"), _chk_853_demo),
        ("8-5-3", "填空題", "偶數索引位置與數值雙重判定 (% 2 == 0)", 5, ("num_lst",), _check_8_5_3_fill),
        ("8-5-3", "練習題", "一週氣溫天數格式輸出 (第 i+1 天氣溫為 Y 度)", 5, ("temps",), _check_8_5_3_practice),
        ("8-5-3", "挑戰題", "超重貨物箱號與超重公斤數查詢 (箱號 i+1, weight-50)", 5, ("weights",), _check_8_5_3_challenge),

        # ----------------------------------------------------------------------
        # 8-5-4 成員查詢與存在性判斷：in 與 not in (共 20 分)
        # ----------------------------------------------------------------------
        ("8-5-4", "範例題", "執行 in 與 not in 成員判定範例", 5, ("demo_vmmbr", "demo_user1", "demo_user2"), _chk_854_demo),
        ("8-5-4", "填空題", "成員運算子 in 黑名單判定", 5, ("blacklist", "filename"), _check_8_5_4_fill),
        ("8-5-4", "練習題", "帳號註冊重複查詢 (if new_user in rgst_usrs)", 5, ("rgst_usrs", "new_user"), _check_8_5_4_practice),
        ("8-5-4", "挑戰題", "購物車防重複加入商品 (in 檢查與 append)", 5, ("cart",), _check_8_5_4_challenge),

        # ----------------------------------------------------------------------
        # 8-5-5 定位元素索引：index() 方法與安全查詢模式 (共 20 分)
        # ----------------------------------------------------------------------
        ("8-5-5", "範例題", "執行 index() 與安全查詢範例", 5, ("demo_clrs", "demo_fyllw", "demo_tg085"), _chk_855_demo),
        ("8-5-5", "填空題", "安全查詢樣式 in 檢查搭配 index() (tg085 in q085)", 5, ("q085", "tg085"), _check_8_5_5_fill),
        ("8-5-5", "練習題", "安全查詢樣板 (目標位於索引 X / 查無此數值)", 5, ("ns2", "tg4"), _check_8_5_5_practice),
        ("8-5-5", "挑戰題", "賽跑名次查詢 (美美 名次為 index + 1)", 5, ("runners",), _check_8_5_5_challenge),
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
        badge = '🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通直接走訪、索引就地更新、雙軌走訪、in 成員查詢與 safe index() 樣板，走訪專家！'
    elif total_score >= 80:
        badge = '🥈 卓越冒險者（銀牌徽章 🥈）—— 表現優異，串列走訪模式與安全查詢掌握純熟！'
    elif total_score >= 60:
        badge = '🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目微調 range 邊界與安全查詢順序！'
    else:
        badge = '🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 8-5：串列走訪模式與成員存在性 —— 自動評分報告")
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
        "unit": "8-5",
        "unit_title": "串列走訪模式與成員存在性",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_8_5.py",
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
auto_grade_unit_8_5()

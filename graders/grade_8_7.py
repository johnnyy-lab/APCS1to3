# ==============================================================================
# 🧪 《PythAPCS123》單元 8-7：列表生成式與動態輸入 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_8_7.py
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
NOTEBOOK_FILE = "PythAPCS123_8-7_list_comprehension_and_dynamic_input.ipynb"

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


def auto_grade_unit_8_7(env=None):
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

    def _is_num(val):
        return isinstance(val, (int, float)) and not isinstance(val, bool)

    def _is_call_name(node, func_name):
        return isinstance(node, ast.Call) and _is_name(node.func, func_name)

    def _has_call_name(tree, func_name):
        return any(_is_call_name(n, func_name) for n in ast.walk(tree))

    def _is_split_call_of(node, var_name):
        return (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "split"
            and _is_name(node.func.value, var_name)
        )

    def _print_calls(tree):
        return [
            node for node in ast.walk(tree)
            if _is_call_name(node, "print")
        ]

    def _expr_contains_str(node, text):
        return any(
            isinstance(sub, ast.Constant) and isinstance(sub.value, str) and text in sub.value
            for sub in ast.walk(node)
        )

    def _assigned_listcomps(tree, target_name):
        result = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and any(_is_name(t, target_name) for t in node.targets):
                if isinstance(node.value, ast.ListComp):
                    result.append(node.value)
                elif (
                    isinstance(node.value, ast.Call)
                    and _is_name(node.value.func, "sorted")
                    and node.value.args
                    and isinstance(node.value.args[0], ast.ListComp)
                ):
                    result.append(node.value.args[0])
        return result

    def _listcomp_iterates_var(lc, var_name):
        return any(_is_name(gen.iter, var_name) for gen in lc.generators)

    def _listcomp_iterates_split(lc, var_name):
        return any(_is_split_call_of(gen.iter, var_name) for gen in lc.generators)

    def _listcomp_has_range(lc):
        return any(_is_call_name(gen.iter, "range") for gen in lc.generators)

    def _node_has_compare_num(node, op_kind, threshold):
        for sub in ast.walk(node):
            if isinstance(sub, ast.Compare):
                operands = [sub.left] + sub.comparators
                for idx, op in enumerate(sub.ops):
                    l_node, r_node = operands[idx], operands[idx + 1]
                    if op_kind == "<":
                        if (isinstance(op, ast.Lt) and _is_const_num(r_node, threshold)) or (
                            isinstance(op, ast.Gt) and _is_const_num(l_node, threshold)
                        ):
                            return True
                    elif op_kind == ">":
                        if (isinstance(op, ast.Gt) and _is_const_num(r_node, threshold)) or (
                            isinstance(op, ast.Lt) and _is_const_num(l_node, threshold)
                        ):
                            return True
                    elif op_kind == ">=":
                        if (isinstance(op, ast.GtE) and _is_const_num(r_node, threshold)) or (
                            isinstance(op, ast.LtE) and _is_const_num(l_node, threshold)
                        ) or (isinstance(op, ast.Gt) and _is_const_num(r_node, threshold - 1)) or (
                            isinstance(op, ast.Lt) and _is_const_num(l_node, threshold - 1)
                        ):
                            return True
        return False

    def _node_has_mod2_eq0(node):
        def _is_mod2(expr):
            return isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Mod) and _is_const_num(expr.right, 2)
        for sub in ast.walk(node):
            if isinstance(sub, ast.Compare):
                operands = [sub.left] + sub.comparators
                for idx, op in enumerate(sub.ops):
                    if isinstance(op, ast.Eq):
                        l_node, r_node = operands[idx], operands[idx + 1]
                        if (_is_mod2(l_node) and _is_const_num(r_node, 0)) or (
                            _is_const_num(l_node, 0) and _is_mod2(r_node)
                        ):
                            return True
        return False

    def _elt_is_double(elt):
        for sub in ast.walk(elt):
            if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.Mult):
                if _is_const_num(sub.left, 2) or _is_const_num(sub.right, 2):
                    return True
            if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.Add):
                if isinstance(sub.left, ast.Name) and isinstance(sub.right, ast.Name) and sub.left.id == sub.right.id:
                    return True
        return False

    def _elt_is_square(elt):
        for sub in ast.walk(elt):
            if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.Pow) and _is_const_num(sub.right, 2):
                return True
            if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.Mult):
                if isinstance(sub.left, ast.Name) and isinstance(sub.right, ast.Name) and sub.left.id == sub.right.id:
                    return True
            if _is_call_name(sub, "pow") and len(sub.args) == 2 and _is_const_num(sub.args[1], 2):
                return True
        return False

    def _has_reverse_sort(tree):
        for n in ast.walk(tree):
            if isinstance(n, ast.Call):
                for kw in n.keywords:
                    if kw.arg == "reverse" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                        return True
                if isinstance(n.func, ast.Attribute) and n.func.attr == "reverse" and not n.args:
                    return True
            if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Slice):
                st = n.slice.step
                if isinstance(st, ast.UnaryOp) and isinstance(st.op, ast.USub) and _is_const_num(st.operand, 1):
                    return True
        return False

    def _safe_eval_listcomp(lc):
        """在僅開放 range 的安全空環境中求值 ListComp。"""
        allowed_targets = set()
        for gen in lc.generators:
            allowed_targets.update(_collect_target_names(gen.target))
        for n in ast.walk(lc):
            if isinstance(n, ast.Attribute):
                return None
            if isinstance(n, ast.Call) and not _is_name(n.func, "range"):
                return None
            if isinstance(n, ast.Name) and n.id not in allowed_targets and n.id != "range":
                return None
        try:
            expr = ast.Expression(lc)
            ast.fix_missing_locations(expr)
            code = compile(expr, "<grader>", "eval")
            return eval(code, {"__builtins__": {"range": range}}, {})
        except Exception:
            return None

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

    def _check_8_7_1_fill(g):
        if g.get("cubes") != [1, 8, 27, 64, 125]:
            return (False, "請在 8-7-1 填空題填入次方數 3 與 range 終點 6！")
        if not has_ih:
            return (True, "列表生成式立方運算式結果正確！")
        entry = _last_cell(lambda e: "cubes" in e["assigned"])
        if entry is None:
            return (False, "請在 8-7-1 填空題完成並執行 cubes 列表生成式！")
        for lc in _assigned_listcomps(entry["tree"], "cubes"):
            if any(
                isinstance(n, ast.BinOp) and isinstance(n.op, ast.Pow) and _is_const_num(n.right, 3)
                for n in ast.walk(lc.elt)
            ):
                return (True, "列表生成式立方運算式產出成功！")
        return (False, "請在 8-7-1 填空題使用列表生成式與 ** 3 計算 cubes！")

    def _check_8_7_1_practice(g):
        ns4 = g.get("ns4")
        doubled = g.get("doubled")
        if not (
            isinstance(ns4, list)
            and len(ns4) > 0
            and all(_is_num(v) for v in ns4)
            and isinstance(doubled, list)
            and doubled == [v * 2 for v in ns4]
        ):
            return (False, "請使用列表生成式產出 doubled = [x * 2 for x in ns4] 並印出！")
        entry = _last_cell(lambda e: "doubled" in e["assigned"] or "ns4" in e["assigned"])
        if entry is None:
            return (False, "請使用列表生成式產出 doubled = [x * 2 for x in ns4] 並印出！")
        tree = entry["tree"]
        ok_lc = any(
            _listcomp_iterates_var(lc, "ns4") and _elt_is_double(lc.elt)
            for lc in _assigned_listcomps(tree, "doubled")
        )
        if ok_lc and bool(_print_calls(tree)):
            return (True, "兩倍數值列表生成式 doubled = [x * 2 for x in ns4] 運算正確！")
        return (False, "請使用列表生成式產出 doubled = [x * 2 for x in ns4] 並印出！")

    def _check_8_7_1_challenge(g):
        other_vars = {"cubes", "failed", "float_nums", "parity", "fahrenheit"}
        target = [2, 4, 6, 8, 10, 12, 14, 16]
        entry = _last_cell(
            lambda e: not (e["assigned"] & other_vars)
            and any(isinstance(n, ast.ListComp) and _listcomp_has_range(n) for n in ast.walk(e["tree"]))
        )
        if entry is None:
            return (False, "請使用列表生成式搭配 range() 一行產出前 8 個正偶數 [2, 4, 6, 8, 10, 12, 14, 16]！")
        for n in ast.walk(entry["tree"]):
            if isinstance(n, ast.ListComp) and _listcomp_has_range(n):
                if _safe_eval_listcomp(n) == target:
                    return (True, "前 8 個正偶數列表生成式求值完全正確！")
        return (False, "請確認列表生成式搭配 range() 產出的結果等於 [2, 4, 6, 8, 10, 12, 14, 16]！")

    def _check_8_7_2_fill(g):
        if g.get("failed") != [48, 59, 30]:
            return (False, "請在 8-7-2 填空題空格填入 if 與不及格門檻 60！")
        if not has_ih:
            return (True, "末端 if 條件過濾不及格分數結果正確！")
        entry = _last_cell(lambda e: "failed" in e["assigned"] or "sc087" in e["assigned"])
        if entry is None:
            return (False, "請在 8-7-2 填空題完成並執行 failed 篩選生成式！")
        for lc in _assigned_listcomps(entry["tree"], "failed"):
            if _listcomp_iterates_var(lc, "sc087") and any(
                _node_has_compare_num(cond, "<", 60)
                for gen in lc.generators
                for cond in gen.ifs
            ):
                return (True, "末端 if 條件過濾不及格分數正確！")
        return (False, "請在 8-7-2 填空題空格填入 if 與不及格門檻 60！")

    def _check_8_7_2_practice(g):
        rn = g.get("raw_numbers")
        ps = g.get("positive_squares")
        if not (
            isinstance(rn, list)
            and len(rn) > 0
            and all(_is_num(v) for v in rn)
            and isinstance(ps, list)
            and ps == [v ** 2 for v in rn if v > 0]
        ):
            return (False, "請使用列表生成式對 raw_numbers 篩選出 > 0 的數並計算平方存入 positive_squares！")
        entry = _last_cell(lambda e: "positive_squares" in e["assigned"] or "raw_numbers" in e["assigned"])
        if entry is None:
            return (False, "請使用列表生成式篩選出 x > 0 並計算平方後印出！")
        tree = entry["tree"]
        ok_lc = any(
            _listcomp_iterates_var(lc, "raw_numbers")
            and _elt_is_square(lc.elt)
            and any(_node_has_compare_num(cond, ">", 0) for gen in lc.generators for cond in gen.ifs)
            for lc in _assigned_listcomps(tree, "positive_squares")
        )
        if ok_lc and bool(_print_calls(tree)):
            return (True, "大於 0 正整數平方生成式過濾輸出正確！")
        return (False, "請使用列表生成式篩選出 x > 0 並計算平方後印出！")

    def _check_8_7_2_challenge(g):
        names = g.get("names")
        an = g.get("a_names")
        if not (
            isinstance(names, list)
            and len(names) > 0
            and isinstance(an, list)
            and an == [w for w in names if isinstance(w, str) and w.lower().startswith("a")]
        ):
            return (False, "請使用列表生成式過濾 names 中開頭為 A 或 a 的名字，存入 a_names 並輸出！")
        entry = _last_cell(lambda e: "a_names" in e["assigned"] or "names" in e["assigned"])
        if entry is None:
            return (False, "請使用列表生成式過濾出開頭為 A 或 a 的名字！")
        tree = entry["tree"]
        ok_lc = any(
            _listcomp_iterates_var(lc, "names") and any(gen.ifs for gen in lc.generators)
            for lc in _assigned_listcomps(tree, "a_names")
        )
        if ok_lc and bool(_print_calls(tree)):
            return (True, "字首 'A' 或 'a' 條件列表生成式篩選輸出正確！")
        return (False, "請使用列表生成式過濾出開頭為 A 或 a 的名字並印出！")

    def _check_8_7_3_fill(g):
        fn = g.get("float_nums")
        if not (isinstance(fn, list) and fn == [1.5, 2.8, 3.2, 4.0] and all(type(v) is float for v in fn)):
            return (False, "請在 8-7-3 填空題填入轉型函數 float！")
        if not has_ih:
            return (True, "浮點數型態轉換 float(x) 結果正確！")
        entry = _last_cell(lambda e: "float_nums" in e["assigned"] or "raw_text" in e["assigned"])
        if entry is None:
            return (False, "請在 8-7-3 填空題完成並執行 float_nums 列表生成式！")
        for lc in _assigned_listcomps(entry["tree"], "float_nums"):
            if _listcomp_iterates_split(lc, "raw_text") and _has_call_name(lc.elt, "float"):
                return (True, "浮點數型態轉換 float(x) 填寫正確！")
        return (False, "請在 8-7-3 填空題填入轉型函數 float！")

    def _check_8_7_3_practice(g):
        ln = g.get("ln")
        if not (isinstance(ln, str) and len(ln.split()) > 0):
            return (False, "請設定非空字串 ln，使用 [int(x) for x in ln.split()] 轉換並輸出總和與平均！")
        entry = _last_cell(lambda e: "ln" in e["assigned"])
        if entry is None:
            return (False, "請使用 [int(x) for x in ln.split()] 轉換並輸出總和與平均！")
        tree = entry["tree"]
        has_lc = any(
            isinstance(n, ast.ListComp) and _listcomp_iterates_split(n, "ln") and _has_call_name(n.elt, "int")
            for n in ast.walk(tree)
        )
        has_fdiv = any(isinstance(n, ast.BinOp) and isinstance(n.op, ast.FloorDiv) for n in ast.walk(tree))
        prints = _print_calls(tree)
        has_sum_lbl = any(_expr_contains_str(p, "總和") for p in prints)
        has_avg_lbl = any(_expr_contains_str(p, "平均") for p in prints)
        if has_lc and _has_call_name(tree, "sum") and has_fdiv and _has_call_name(tree, "len") and has_sum_lbl and has_avg_lbl:
            return (True, "同行字串轉整數串列與 sum/avg 計算正確！")
        return (False, "請使用 [int(x) for x in ln.split()] 轉換並輸出「總和」與「平均」！")

    def _check_8_7_3_challenge(g):
        ri = g.get("raw_input")
        if not (isinstance(ri, str) and len(ri.split()) > 0):
            return (False, "請設定非空字串 raw_input，轉整數過濾正整數並印出串列、總和與最大值！")
        entry = _last_cell(lambda e: "raw_input" in e["assigned"])
        if entry is None:
            return (False, "請將 raw_input 字串轉整數並只保留正整數，印出串列、總和與最大值！")
        tree = entry["tree"]
        has_lc = any(
            isinstance(n, ast.ListComp)
            and _listcomp_iterates_split(n, "raw_input")
            and _has_call_name(n.elt, "int")
            and any(_node_has_compare_num(cond, ">", 0) for gen in n.generators for cond in gen.ifs)
            for n in ast.walk(tree)
        )
        if has_lc and _has_call_name(tree, "sum") and _has_call_name(tree, "max") and bool(_print_calls(tree)):
            return (True, "同行輸入字串過濾正整數並輸出總和與最大值正確！")
        return (False, "請將 raw_input 字串轉整數並只保留 > 0 正整數，印出總和與最大值！")

    def _check_8_7_4_fill(g):
        if g.get("parity") != ["Odd", "Even", "Odd", "Even", "Odd", "Even"]:
            return (False, "請在 8-7-4 填空題空格依序填入 if 與 else！")
        if not has_ih:
            return (True, "前置 if-else 三元運算奇偶性標籤結果正確！")
        entry = _last_cell(lambda e: "parity" in e["assigned"] or "ns087" in e["assigned"])
        if entry is None:
            return (False, "請在 8-7-4 填空題完成並執行 parity 列表生成式！")
        for lc in _assigned_listcomps(entry["tree"], "parity"):
            if isinstance(lc.elt, ast.IfExp):
                return (True, "前置 if-else 三元運算奇偶性標籤正確！")
        return (False, "請在 8-7-4 填空題使用前置 if-else 產生 parity！")

    def _check_8_7_4_practice(g):
        prcs = g.get("prcs")
        dp = g.get("dscn_prcs")
        if not (
            isinstance(prcs, list)
            and len(prcs) > 0
            and all(_is_num(p) for p in prcs)
            and isinstance(dp, list)
            and dp == [p - 20 if p >= 100 else p for p in prcs]
        ):
            return (False, "請使用前置 if-else 生成式對 prcs 計算滿百折 20 存入 dscn_prcs 並印出！")
        entry = _last_cell(lambda e: "dscn_prcs" in e["assigned"] or "prcs" in e["assigned"])
        if entry is None:
            return (False, "請使用前置 if-else 生成式：滿百折 20，未滿百維持原價！")
        tree = entry["tree"]
        ok_lc = any(
            _listcomp_iterates_var(lc, "prcs") and isinstance(lc.elt, ast.IfExp)
            for lc in _assigned_listcomps(tree, "dscn_prcs")
        )
        if ok_lc and bool(_print_calls(tree)):
            return (True, "滿百折 20 前置 if-else 折扣計算輸出正確！")
        return (False, "請使用前置 if-else 生成式：滿百折 20，未滿百維持原價並印出！")

    def _check_8_7_4_challenge(g):
        sc = g.get("scores")
        ss = g.get("safe_scores")
        if not (
            isinstance(sc, list)
            and len(sc) > 0
            and all(_is_num(v) for v in sc)
            and isinstance(ss, list)
            and ss == [v if v >= 0 else 0 for v in sc]
        ):
            return (False, "請使用前置 if-else 將 scores 中的負分替換為 0 存入 safe_scores，並計算 sum()！")
        entry = _last_cell(lambda e: "safe_scores" in e["assigned"] or "scores" in e["assigned"])
        if entry is None:
            return (False, "請使用前置 if-else 將負分替換為 0，並計算 safe_scores 的總得分！")
        tree = entry["tree"]
        ok_lc = any(
            _listcomp_iterates_var(lc, "scores") and isinstance(lc.elt, ast.IfExp)
            for lc in _assigned_listcomps(tree, "safe_scores")
        )
        if ok_lc and _has_call_name(tree, "sum") and bool(_print_calls(tree)):
            return (True, "負分歸零前置三元列表生成式計算正確！")
        return (False, "請使用前置 if-else 將負分替換為 0，並使用 sum() 計算總得分後印出！")

    def _check_8_7_5_fill(g):
        if g.get("fahrenheit") != [32, 59, 77, 86, 104]:
            return (False, "請在 8-7-5 填空題空格填入除數 5 與常數 32！")
        if not has_ih:
            return (True, "華氏轉換公式生成式結果正確！")
        entry = _last_cell(lambda e: "fahrenheit" in e["assigned"] or "celsius" in e["assigned"])
        if entry is None:
            return (False, "請在 8-7-5 填空題完成並執行 fahrenheit 列表生成式！")
        for lc in _assigned_listcomps(entry["tree"], "fahrenheit"):
            if _listcomp_iterates_var(lc, "celsius"):
                return (True, "華氏轉換公式生成式 [c * 9 // 5 + 32 for c in celsius] 正確！")
        return (False, "請在 8-7-5 填空題使用對 celsius 的列表生成式計算 fahrenheit！")

    def _check_8_7_5_practice(g):
        ns6 = g.get("ns6")
        if not (isinstance(ns6, list) and len(ns6) > 0 and all(_is_num(v) for v in ns6)):
            return (False, "請設定非空串列 ns6，篩選出偶數且 > 50 的數值由大到小排序後印出！")
        entry = _last_cell(lambda e: "ns6" in e["assigned"])
        if entry is None:
            return (False, "請以列表生成式篩選出偶數且 > 50 之數值，由大到小排序後輸出！")
        tree = entry["tree"]
        has_lc = any(
            isinstance(n, ast.ListComp)
            and _listcomp_iterates_var(n, "ns6")
            and any(_node_has_mod2_eq0(cond) for gen in n.generators for cond in gen.ifs)
            and any(_node_has_compare_num(cond, ">", 50) for gen in n.generators for cond in gen.ifs)
            for n in ast.walk(tree)
        )
        if not (has_lc and _has_reverse_sort(tree) and bool(_print_calls(tree))):
            return (False, "請以列表生成式篩選出偶數且 > 50 之數值，由大到小排序後輸出！")
        if "filtered" in entry["assigned"] and "filtered" in g:
            expected = sorted([v for v in ns6 if v % 2 == 0 and v > 50], reverse=True)
            if g["filtered"] != expected:
                return (False, "filtered 的內容或排序順序不正確，請確認篩選偶數且 > 50 並由大到小排序！")
        # 輕量隔離沙盒：覆寫頂層 ns6 驗證雙測資輸出（防改變數名但誤寫 or 或升序排序）
        import io as _io_875
        import copy as _copy_875
        for _test_ns6, _exp_out in (
            ([12, 45, 68, 73, 90, 31, 24], "[90, 68]"),
            ([52, 60, 10], "[60, 52]"),
            ([70, 52, 90, 60, 11], "[90, 70, 60, 52]"),
        ):
            _t = _copy_875.deepcopy(tree)
            _replaced = False
            _new_body = []
            for _stmt in _t.body:
                if (
                    not _replaced
                    and isinstance(_stmt, ast.Assign)
                    and len(_stmt.targets) == 1
                    and isinstance(_stmt.targets[0], ast.Name)
                    and _stmt.targets[0].id == "ns6"
                ):
                    _replaced = True
                    _val_node = ast.parse(repr(_test_ns6), mode="eval").body
                    _ns_stmt = ast.Assign(
                        targets=[ast.Name(id="ns6", ctx=ast.Store())],
                        value=_val_node,
                    )
                    ast.copy_location(_ns_stmt, _stmt)
                    ast.fix_missing_locations(_ns_stmt)
                    _new_body.append(_ns_stmt)
                    continue
                _new_body.append(_stmt)
            if not _replaced:
                break
            _t.body = _new_body
            ast.fix_missing_locations(_t)
            _buf = _io_875.StringIO()
            _old_out = sys.stdout
            _ns = {"__name__": "__main__"}
            try:
                sys.stdout = _buf
                exec(compile(_t, "<student>", "exec"), _ns, _ns)
            except Exception:
                return (False, "執行 8-7-5 練習題時發生錯誤，請檢查篩選與排序邏輯！")
            finally:
                sys.stdout = _old_out
            if _exp_out not in _buf.getvalue():
                return (False, f"8-7-5 練習題輸出不符預期：當 ns6={_test_ns6} 時應輸出 {_exp_out}（偶數且 > 50，由大到小）！")
        return (True, "複合條件 (偶數且 > 50) 篩選與降序排序輸出正確！")

    def _check_8_7_5_challenge(g):
        ds = g.get("data_str")
        if not (isinstance(ds, str) and len(ds.split()) > 0):
            return (False, "請設定非空字串 data_str，完成轉整數、及格篩選、人數與平均計算！")
        entry = _last_cell(lambda e: "data_str" in e["assigned"])
        if entry is None:
            return (False, "請完成整數轉型、及格篩選並計算及格人數與及格平均！")
        tree = entry["tree"]
        has_split = any(_is_split_call_of(n, "data_str") for n in ast.walk(tree))
        has_pass_lc = any(
            isinstance(n, ast.ListComp)
            and any(_node_has_compare_num(cond, ">=", 60) for gen in n.generators for cond in gen.ifs)
            for n in ast.walk(tree)
        )
        has_fdiv = any(isinstance(n, ast.BinOp) and isinstance(n.op, ast.FloorDiv) for n in ast.walk(tree))
        if (
            has_split
            and _has_call_name(tree, "int")
            and has_pass_lc
            and _has_call_name(tree, "len")
            and _has_call_name(tree, "sum")
            and has_fdiv
            and bool(_print_calls(tree))
        ):
            return (True, "字串拆分、及格篩選、人數與平均計算綜合通關！")
        return (False, "請完成整數轉型、及格（>= 60）列表生成式篩選並計算及格人數與平均！")

    def _demo_check(names, value_check, ok_msg, fail_msg):
        if value_check(env):
            return (True, ok_msg)
        return (False, fail_msg)

    def _chk_871_demo(g):
        return _demo_check(
            ("demo_tsq", "demo_csq", "demo_lngt"),
            lambda e: (
                e.get("demo_tsq") == [1, 4, 9, 16, 25]
                and e.get("demo_csq") == [1, 4, 9, 16, 25]
                and e.get("demo_lngt") == [5, 6, 3, 8]
            ),
            "範例 8-7-1 已執行！",
            "請先執行 8-7-1 的範例儲存格（▶ 播放鍵）。",
        )

    def _chk_872_demo(g):
        return _demo_check(
            ("demo_evns", "demo_hbig", "demo_lf087"),
            lambda e: (
                e.get("demo_evns") == [12, 18, 24, 30]
                and e.get("demo_hbig") == [6, 9, 12, 15]
                and e.get("demo_lf087") == ["apple", "banana", "watermelon"]
            ),
            "範例 8-7-2 已執行！",
            "請先執行 8-7-2 的範例儲存格（▶ 播放鍵）。",
        )

    def _chk_873_demo(g):
        return _demo_check(
            ("demo_sinpt", "demo_sc087"),
            lambda e: (
                e.get("demo_sinpt") == "25 80 15 90 60"
                and e.get("demo_sc087") == [25, 80, 15, 90, 60]
            ),
            "範例 8-7-3 已執行！",
            "請先執行 8-7-3 的範例儲存格（▶ 播放鍵）。",
        )

    def _chk_874_demo(g):
        return _demo_check(
            ("demo_stgs", "demo_clpp", "demo_ponly"),
            lambda e: (
                e.get("demo_stgs") == ["Pass", "Fail", "Pass", "Fail", "Pass"]
                and e.get("demo_clpp") == [15, 0, 28, 0, 0, 7]
                and e.get("demo_ponly") == [85, 92, 70]
            ),
            "範例 8-7-4 已執行！",
            "請先執行 8-7-4 的範例儲存格（▶ 播放鍵）。",
        )

    def _chk_875_demo(g):
        return _demo_check(
            ("demo_clnd", "demo_tchrs"),
            lambda e: (
                e.get("demo_clnd") == ["ALICE", "BOB", "CHARLIE", "DAVID"]
                and e.get("demo_tchrs") == 17
            ),
            "範例 8-7-5 已執行！",
            "請先執行 8-7-5 的範例儲存格（▶ 播放鍵）。",
        )

    test_cases = [
        # ----------------------------------------------------------------------
        # 8-7-1 列表生成式基礎語法：[運算式 for 變數 in 迭代對象] (共 20 分)
        # ----------------------------------------------------------------------
        ("8-7-1", "範例題", "執行傳統寫法 vs 列表生成式對照範例", 5, ("demo_tsq", "demo_csq", "demo_lngt"), _chk_871_demo),
        ("8-7-1", "填空題", "列表生成式立方數計算 ([x ** 3 for x in range(1, 6)])", 5, ("cubes",), _check_8_7_1_fill),
        ("8-7-1", "練習題", "整數兩倍串列生成 (doubled = [x * 2 for x in ns4])", 5, ("ns4", "doubled"), _check_8_7_1_practice),
        ("8-7-1", "挑戰題", "前 8 個正偶數一行生成 ([2, 4, ... 16])", 5, (), _check_8_7_1_challenge),

        # ----------------------------------------------------------------------
        # 8-7-2 列表生成式搭配條件篩選：[... if 條件] (共 20 分)
        # ----------------------------------------------------------------------
        ("8-7-2", "範例題", "執行末端 if 過濾元素範例", 5, ("demo_evns", "demo_hbig", "demo_lf087"), _chk_872_demo),
        ("8-7-2", "填空題", "末端 if 篩選不及格分數 ([s for s in sc087 if s < 60])", 5, ("failed", "sc087"), _check_8_7_2_fill),
        ("8-7-2", "練習題", "正整數平方篩選 ([x ** 2 for x in raw_numbers if x > 0])", 5, ("raw_numbers", "positive_squares"), _check_8_7_2_practice),
        ("8-7-2", "挑戰題", "A 開頭名字字首過濾 (a_names 篩選)", 5, ("names", "a_names"), _check_8_7_2_challenge),

        # ----------------------------------------------------------------------
        # 8-7-3 APCS 必備同行數值動態輸入 (共 20 分)
        # ----------------------------------------------------------------------
        ("8-7-3", "範例題", "執行同行多筆整數輸入統計範例", 5, ("demo_sinpt", "demo_sc087"), _chk_873_demo),
        ("8-7-3", "填空題", "逗號切分浮點數轉型 ([float(x) for x in ...])", 5, ("float_nums", "raw_text"), _check_8_7_3_fill),
        ("8-7-3", "練習題", "同行整數輸入轉換與總和平均 ([int(x) for x in ln.split()])", 5, ("ln",), _check_8_7_3_practice),
        ("8-7-3", "挑戰題", "同行輸入正整數過濾與極值總和統計", 5, ("raw_input",), _check_8_7_3_challenge),

        # ----------------------------------------------------------------------
        # 8-7-4 雙重分支與三元運算生成式：[值A if 條件 else 值B for ...] (共 20 分)
        # ----------------------------------------------------------------------
        ("8-7-4", "範例題", "執行前置三元 vs 末端過濾範例", 5, ("demo_stgs", "demo_clpp", "demo_ponly"), _chk_874_demo),
        ("8-7-4", "填空題", "三元運算前置 if-else 奇偶標籤生成 (parity)", 5, ("parity", "ns087"), _check_8_7_4_fill),
        ("8-7-4", "練習題", "滿百折 20 前置三元折扣計算 (dscn_prcs)", 5, ("prcs", "dscn_prcs"), _check_8_7_4_practice),
        ("8-7-4", "挑戰題", "負分歸零與總分加總 (safe_scores 與 sum)", 5, ("scores", "safe_scores"), _check_8_7_4_challenge),

        # ----------------------------------------------------------------------
        # 8-7-5 列表生成式實戰綜合特訓 (共 20 分)
        # ----------------------------------------------------------------------
        ("8-7-5", "範例題", "執行文字清洗與嵌套統計範例", 5, ("demo_clnd", "demo_tchrs"), _chk_875_demo),
        ("8-7-5", "填空題", "攝氏轉華氏溫度生成式公式填空 (fahrenheit)", 5, ("fahrenheit", "celsius"), _check_8_7_5_fill),
        ("8-7-5", "練習題", "偶數且大於 50 數值過濾與降序排序 (filtered.sort)", 5, ("ns6",), _check_8_7_5_practice),
        ("8-7-5", "挑戰題", "APCS 及格人數與及格平均綜合解題", 5, ("data_str",), _check_8_7_5_challenge),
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
        badge = '🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通基礎列表生成式、末端 if 篩選、同行動態輸入與前置三元運算，Pythonic 代碼藝術家！'
    elif total_score >= 80:
        badge = '🥈 卓越冒險者（銀牌徽章 🥈）—— 表現優異，列表生成式語法架構與條件分支運用自如！'
    elif total_score >= 60:
        badge = '🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目微調 if-else 位置與型態轉型！'
    else:
        badge = '🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 8-7：列表生成式與動態輸入 —— 自動評分報告")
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
        "unit": "8-7",
        "unit_title": "列表生成式與動態輸入",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_8_7.py",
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
auto_grade_unit_8_7()

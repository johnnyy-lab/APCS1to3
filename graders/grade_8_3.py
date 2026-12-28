# ==============================================================================
# 🧪 《PythAPCS123》單元 8-3：常用串列方法 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_8_3.py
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
NOTEBOOK_FILE = "PythAPCS123_8-3_common_list_methods.ipynb"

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


def auto_grade_unit_8_3(env=None):
    import io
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
        "正整數及格名單過濾收集器",
        "3 的倍數收集生成器",
        "堆疊出牌模擬器",
        "排隊叫號隊列模擬",
        "哨兵隊長加頂儀",
        "保持遞增之排序插入模擬",
        "瑕疵品批號剔除器",
        "重複值全數連根拔起",
        "逆序倒數就地計時器",
        "雙端操作模擬器",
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

    def _has_method(tree, names):
        return any(
            isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in names
            for n in ast.walk(tree)
        )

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

    # --- 填空題 ---
    def _chk_831_fill(g):
        c = _latest_cell(cells, lambda c: "cllc_itms" in c["top_names"])
        if c is not None:
            if not _has_method(c["tree"], ("append",)):
                return (False, "請在 8-3-1 填空題空格填入方法名稱 append！")
            ok, _, ns = _run_sandbox(c["tree"])
            if ok and ns.get("cllc_itms") == [100, 200]:
                return (True, "使用 .append(100) 與 .append(200) 動態追加成功！")
            return (False, "請在 8-3-1 填空題空格填入方法名稱 append！")
        if env.get("cllc_itms") == [100, 200]:
            return (True, "使用 .append(100) 與 .append(200) 動態追加成功！")
        return (False, "請在 8-3-1 填空題空格填入方法名稱 append！")

    def _chk_832_fill(g):
        c = _latest_cell(cells, lambda c: {"nums", "last_item"} <= c["top_names"])
        if c is not None:
            if not _has_method(c["tree"], ("pop",)):
                return (False, "請在 8-3-2 填空題空格填入方法名稱 pop！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"nums": [7, 8, 9]})
            if (ok1 and ns1.get("last_item") == 30 and ns1.get("nums") == [10, 20]
                    and ok2 and ns2.get("last_item") == 9 and ns2.get("nums") == [7, 8]):
                return (True, "使用 .pop() 成功彈出並保存末端元素！")
            return (False, "請在 8-3-2 填空題空格填入方法名稱 pop！")
        if env.get("last_item") == 30 and env.get("nums") == [10, 20]:
            return (True, "使用 .pop() 成功彈出並保存末端元素！")
        return (False, "請在 8-3-2 填空題空格填入方法名稱 pop！")

    def _chk_833_fill(g):
        c = _latest_cell(cells, lambda c: "ns083" in c["top_names"])
        if c is not None:
            if not _has_method(c["tree"], ("insert",)):
                return (False, "請在 8-3-3 填空題空格填入方法名稱 insert！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"ns083": [1, 3]})
            if ok1 and ns1.get("ns083") == [10, 20, 30] and ok2 and ns2.get("ns083") == [1, 20, 3]:
                return (True, "使用 .insert(1, 20) 插入指定位置成功！")
            return (False, "請在 8-3-3 填空題空格填入方法名稱 insert！")
        if env.get("ns083") == [10, 20, 30]:
            return (True, "使用 .insert(1, 20) 插入指定位置成功！")
        return (False, "請在 8-3-3 填空題空格填入方法名稱 insert！")

    def _chk_834_fill(g):
        c = _latest_cell(cells, lambda c: "members" in c["top_names"])
        if c is not None:
            if not _has_method(c["tree"], ("remove",)):
                return (False, "請在 8-3-4 填空題空格填入方法名稱 remove！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"members": ["X", "Bob", "Y"]})
            if ok1 and ns1.get("members") == ["Alice", "Charlie"] and ok2 and ns2.get("members") == ["X", "Y"]:
                return (True, "使用 .remove('Bob') 精準移除元素成功！")
            return (False, "請在 8-3-4 填空題空格填入方法名稱 remove！")
        if env.get("members") == ["Alice", "Charlie"]:
            return (True, "使用 .remove('Bob') 精準移除元素成功！")
        return (False, "請在 8-3-4 填空題空格填入方法名稱 remove！")

    def _chk_835_fill(g):
        c = _latest_cell(cells, lambda c: "letters" in c["top_names"])
        if c is not None:
            if not _has_method(c["tree"], ("reverse",)):
                return (False, "請在 8-3-5 填空題空格填入方法名稱 reverse！")
            ok1, _, ns1 = _run_sandbox(c["tree"])
            ok2, _, ns2 = _run_with_overrides(c["tree"], {"letters": [1, 2, 3, 4]})
            if ok1 and ns1.get("letters") == ["C", "B", "A"] and ok2 and ns2.get("letters") == [4, 3, 2, 1]:
                return (True, "呼叫 .reverse() 完成原地就地反轉！")
            return (False, "請在 8-3-5 填空題空格填入方法名稱 reverse！")
        if env.get("letters") == ["C", "B", "A"]:
            return (True, "呼叫 .reverse() 完成原地就地反轉！")
        return (False, "請在 8-3-5 填空題空格填入方法名稱 reverse！")

    # --- 練習題 ---
    def _chk_831_prac(g):
        c = _find_by_tag_or_fallback(
            "正整數及格名單過濾收集器",
            lambda c: ("passed_list" in c["top_names"] and _has_method(c["tree"], ("append",)))
            or (_has_method(c["tree"], ("append",)) and _has_node(c["tree"], ast.Starred)
                and _has_node(c["tree"], ast.If) and not _has_method(c["tree"], ("insert", "pop", "reverse"))
                and not _has_node(c["tree"], ast.Mod)),
        )
        if c is None or not (_has_method(c["tree"], ("append",)) and _has_node(c["tree"], ast.Starred)):
            return (False, "請讀入 rows83 筆成績，若 >= 60 則 append 進 passed_list 並以 print(*passed_list) 印出！")
        cases = [("4\n85\n42\n90\n58\n", "85 90"), ("3\n70\n60\n100\n", "70 60 100")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "及格名單輸出不符（注意 60 分含邊界為及格！）")
        return (True, "及格分數 append 收集與 print(*passed_list) 輸出完全正確！")

    def _chk_832_prac(g):
        c = _find_by_tag_or_fallback(
            "堆疊出牌模擬器",
            lambda c: _has_str_lit(c["tree"], "Play card:") and _has_str_lit(c["tree"], "Remaining:"),
        )
        if c is None or not _has_method(c["tree"], ("pop",)):
            return (False, "請連續呼叫 cards.pop() 出牌兩次，依序印出出的牌與剩餘牌組！")
        cases = [
            ({"cards": ["Spade A", "Heart K", "Diamond Q"]}, ["Play card: Diamond Q", "Play card: Heart K", "Remaining: Spade A"]),
            ({"cards": ["Card 1", "Card 2", "Card 3"]}, ["Play card: Card 3", "Play card: Card 2", "Remaining: Card 1"]),
        ]
        for ov, exp in cases:
            ok, out, _ = _run_with_overrides(c["tree"], ov)
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            if not ok or lines != exp:
                return (False, "出牌模擬輸出不符：兩行 Play card: 與一行 Remaining:！")
        return (True, "兩回合 cards.pop() 出牌與剩餘牌組輸出完全正確！")

    def _chk_833_prac(g):
        c = _find_by_tag_or_fallback(
            "哨兵隊長加頂儀",
            lambda c: ("sentry3" in c["top_names"] and _has_method(c["tree"], ("insert",)))
            or (_has_method(c["tree"], ("insert",)) and not _has_method(c["tree"], ("append", "pop", "reverse"))
                and "ns083" not in c["top_names"]),
        )
        if c is None or not _has_method(c["tree"], ("insert",)):
            return (False, "請讀入 3 個整數存入 sentry3，並使用 sentry3.insert(0, 0) 在首位插入哨兵 0！")
        cases = [("5\n10\n15\n", "[0, 5, 10, 15]"), ("99\n88\n77\n", "[0, 99, 88, 77]")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "哨兵插入輸出不符，請確認首位插入 0 後印出串列！")
        return (True, "最前端哨兵 sentry3.insert(0, 0) 插入輸出完全正確！")

    def _chk_834_prac(g):
        c = _find_by_tag_or_fallback(
            "瑕疵品批號剔除器",
            lambda c: _has_str_lit(c["tree"], "NOT FOUND") and _has_method(c["tree"], ("remove",)),
        )
        if c is None or not (_has_method(c["tree"], ("remove",)) and _has_node(c["tree"], ast.In)):
            return (False, "請檢查 defect_batch 是否在 batches 中，存在則 remove 並印出，否則印出 NOT FOUND！")
        cases = [("303\n", "101 202 404 505"), ("999\n", "NOT FOUND"), ("101\n", "202 303 404 505")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "瑕疵品剔除輸出不符（存在時 print(*batches)，不存在時 NOT FOUND）！")
        return (True, "瑕疵批號 in 存在檢查與 .remove() 剔除完全正確！")

    def _chk_835_prac(g):
        c = _find_by_tag_or_fallback(
            "逆序倒數就地計時器",
            lambda c: ("countdown" in c["top_names"] and _has_method(c["tree"], ("reverse",)))
            or (_has_method(c["tree"], ("reverse",)) and _has_node(c["tree"], ast.Starred)
                and not _has_method(c["tree"], ("append", "insert", "pop"))),
        )
        if c is None or not (_has_method(c["tree"], ("reverse",)) and _has_node(c["tree"], ast.Starred)):
            return (False, "請使用 countdown.reverse() 進行原地反轉並以 print(*countdown) 印出！")
        cases = [("1\n2\n3\n4\n", "4 3 2 1"), ("10\n20\n30\n40\n", "40 30 20 10")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "倒數輸出不符，請確認就地反轉後以 print(*...) 解包輸出！")
        return (True, "countdown.reverse() 就地反轉與 print(*countdown) 輸出完全正確！")

    # --- 挑戰題 ---
    def _chk_831_chal(g):
        c = _find_by_tag_or_fallback(
            "3 的倍數收集生成器",
            lambda c: ("multiples" in c["top_names"] and _has_method(c["tree"], ("append",)))
            or (_has_method(c["tree"], ("append",)) and _has_node(c["tree"], ast.Mod)
                and not _has_method(c["tree"], ("insert", "pop", "reverse"))),
        )
        if c is None or not _has_method(c["tree"], ("append",)):
            return (False, "請走訪 1 到 mult83，將 3 的倍數 append 入串列並以 print(*...) 印出！")
        cases = [("10\n", "3 6 9"), ("6\n", "3 6")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "3 的倍數收集輸出不符（例如 10 → 3 6 9）！")
        return (True, "迴圈中倍數過濾與 append 收集完全正確！")

    def _chk_832_chal(g):
        c = _find_by_tag_or_fallback(
            "排隊叫號隊列模擬",
            lambda c: _has_str_lit(c["tree"], "Served:") and _has_str_lit(c["tree"], "ALL SERVED!"),
        )
        if c is None or not (_has_method(c["tree"], ("pop",)) and _has_node(c["tree"], (ast.For, ast.While))):
            return (False, "請以迴圈呼叫 queue.pop(0) 看診 k 次並輸出 Served: 病患，最後通報剩餘或 ALL SERVED!！")
        ok1, out1, _ = _run_sandbox(c["tree"], "2\n")
        l1 = [ln.strip() for ln in out1.splitlines() if ln.strip()]
        ok2, out2, _ = _run_sandbox(c["tree"], "3\n")
        l2 = [ln.strip() for ln in out2.splitlines() if ln.strip()]
        cond1 = (ok1 and len(l1) == 3 and l1[0] == "Served: Patient 1" and l1[1] == "Served: Patient 2"
                 and l1[2] in ("Remaining: ['Patient 3']", "['Patient 3']"))
        cond2 = (ok2 and l2 == ["Served: Patient 1", "Served: Patient 2", "Served: Patient 3", "ALL SERVED!"])
        if not (cond1 and cond2):
            return (False, "FIFO 叫號模擬不符：請依序 pop(0) 印出 Served，有剩餘印剩餘串列、清空印 ALL SERVED!！")
        return (True, "佇列首位 queue.pop(0) 移出與狀態通報完全正確！")

    def _chk_833_chal(g):
        c = _find_by_tag_or_fallback(
            "保持遞增之排序插入模擬",
            lambda c: ("sorted_list" in c["top_names"] and _has_method(c["tree"], ("insert",)))
            or (_has_method(c["tree"], ("insert",)) and _has_method(c["tree"], ("append",))
                and not _has_method(c["tree"], ("pop", "reverse"))),
        )
        if c is None or not _has_method(c["tree"], ("insert",)):
            return (False, "請找出首個大於 ins_num 的位置進行 insert(i, ins_num)，維持遞增並印出！")
        cases = [("25\n", "10 20 25 30 40"), ("5\n", "5 10 20 30 40"), ("50\n", "10 20 30 40 50")]
        for inp, exp in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "排序插入結果不符，請檢查頭、中、尾三種插入位置！")
        return (True, "遞增排序位置尋找與 insert(i, x) 插入完全正確！")

    def _chk_834_chal(g):
        c = _find_by_tag_or_fallback(
            "重複值全數連根拔起",
            lambda c: ("twos_bag" in c["top_names"] and _has_method(c["tree"], ("remove",)))
            or (_has_method(c["tree"], ("remove",)) and _has_node(c["tree"], (ast.For, ast.While))),
        )
        if c is None or not (_has_method(c["tree"], ("remove",)) and _has_node(c["tree"], (ast.For, ast.While))):
            return (False, "請使用 while 2 in twos_bag: 反覆呼叫 twos_bag.remove(2) 清理所有 2！")
        cases = [
            ({"twos_bag": [1, 2, 3, 2, 4, 2, 5]}, "[1, 3, 4, 5]"),
            ({"twos_bag": [2, 2, 9, 2, 8]}, "[9, 8]"),
        ]
        for ov, exp in cases:
            ok, out, _ = _run_with_overrides(c["tree"], ov)
            if not ok or out.strip() != exp:
                return (False, "清除結果不符，請確認串列中所有 2 都已移除！")
        return (True, "while in 迴圈全數移除重複元素完全正確！")

    def _chk_835_chal(g):
        c = _find_by_tag_or_fallback(
            "雙端操作模擬器",
            lambda c: ("buffer" in c["top_names"] and _has_method(c["tree"], ("reverse",)))
            or (_has_method(c["tree"], ("append",)) and _has_method(c["tree"], ("insert",))
                and _has_method(c["tree"], ("pop",)) and _has_method(c["tree"], ("reverse",))),
        )
        if c is None or not (_has_method(c["tree"], ("append",)) and _has_method(c["tree"], ("insert",))
                             and _has_method(c["tree"], ("pop",)) and _has_method(c["tree"], ("reverse",))
                             and _has_node(c["tree"], ast.Starred)):
            return (False, "請依序執行 append(40), insert(0, 0), pop(), reverse() 並以 print(*buffer) 印出！")
        cases = [
            ({"buffer": [10, 20, 30]}, "30 20 10 0"),
            ({"buffer": [1, 2]}, "2 1 0"),
        ]
        for ov, exp in cases:
            ok, out, _ = _run_with_overrides(c["tree"], ov)
            if not ok or out.strip() != exp:
                return (False, "四步操作結果不符，請確認順序為 append→insert→pop→reverse！")
        return (True, "四大串列方法四部曲模擬輸出完全正確！")

    test_cases = [
        # 8-3-1
        ("8-3-1", "範例題", ".append() 追加元素範例 (demo_cart, demo_evens)", 5, ("demo_cart", "demo_evens"),
         lambda g: _demo_check(
             {"demo_cart", "demo_evens"},
             lambda ns: ns.get("demo_cart") == ["Apple", "Banana", "Milk"] and ns.get("demo_evens") == [2, 4, 6, 8, 10],
             "已成功執行 8-3-1 範例程式！",
             "請點擊 8-3-1 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-3-1", "填空題", "呼叫 append 方法依序追加 (cllc_itms)", 5, ("cllc_itms",), _chk_831_fill),
        ("8-3-1", "練習題", "及格名單過濾收集器 (passed_list.append)", 5, (), _chk_831_prac),
        ("8-3-1", "挑戰題", "3 的倍數收集生成器 (multiples.append)", 5, (), _chk_831_chal),

        # 8-3-2
        ("8-3-2", "範例題", ".pop() 彈出元素範例 (demo_tplt, demo_bplt, demo_stack)", 5, ("demo_tplt", "demo_bplt", "demo_stack"),
         lambda g: _demo_check(
             {"demo_tplt", "demo_bplt", "demo_stack"},
             lambda ns: (ns.get("demo_tplt") == "Plate 3"
                         and ns.get("demo_bplt") == "Plate 1"
                         and ns.get("demo_stack") == ["Plate 2"]),
             "已成功執行 8-3-2 範例程式！",
             "請點擊 8-3-2 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-3-2", "填空題", "呼叫 pop() 彈出末端元素 (last_item, nums)", 5, ("last_item", "nums"), _chk_832_fill),
        ("8-3-2", "練習題", "堆疊出牌模擬器 (cards.pop())", 5, (), _chk_832_prac),
        ("8-3-2", "挑戰題", "FIFO 佇列模擬器 (queue.pop(0) 叫號看診)", 5, (), _chk_832_chal),

        # 8-3-3
        ("8-3-3", "範例題", ".insert() 指定位置插入範例 (demo_queue)", 5, ("demo_queue",),
         lambda g: _demo_check(
             {"demo_queue"},
             lambda ns: ns.get("demo_queue") == ["Alice", "Bob", "Charlie", "David"],
             "已成功執行 8-3-3 範例程式！",
             "請點擊 8-3-3 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-3-3", "填空題", "呼叫 insert(1, 20) 完成中間插入 (ns083)", 5, ("ns083",), _chk_833_fill),
        ("8-3-3", "練習題", "哨兵隊長加頂儀 (sentry3.insert(0, 0))", 5, (), _chk_833_prac),
        ("8-3-3", "挑戰題", "保持遞增之排序插入模擬 (sorted_list.insert)", 5, (), _chk_833_chal),

        # 8-3-4
        ("8-3-4", "範例題", ".remove() 依值刪除範例 (demo_itms)", 5, ("demo_itms",),
         lambda g: _demo_check(
             {"demo_itms"},
             lambda ns: ns.get("demo_itms") == ["Sword", "Potion", "Shield"],
             "已成功執行 8-3-4 範例程式！",
             "請點擊 8-3-4 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-3-4", "填空題", "呼叫 remove('Bob') 移除名冊成員", 5, ("members",), _chk_834_fill),
        ("8-3-4", "練習題", "瑕疵品批號剔除器 (batches.remove)", 5, (), _chk_834_prac),
        ("8-3-4", "挑戰題", "重複值全數連根拔起 (twos_bag.remove(2))", 5, (), _chk_834_chal),

        # 8-3-5
        ("8-3-5", "範例題", ".reverse() 原地反轉範例 (demo_ns083)", 5, ("demo_ns083",),
         lambda g: _demo_check(
             {"demo_ns083"},
             lambda ns: ns.get("demo_ns083") == [5, 4, 3, 2, 1],
             "已成功執行 8-3-5 範例程式！",
             "請點擊 8-3-5 範例儲存格的『▶ 播放鍵』執行！"
         )),
        ("8-3-5", "填空題", "呼叫 reverse() 原地反轉 (letters)", 5, ("letters",), _chk_835_fill),
        ("8-3-5", "練習題", "逆序倒數就地計時器 (countdown.reverse())", 5, (), _chk_835_prac),
        ("8-3-5", "挑戰題", "雙端操作模擬器 (append, insert, pop, reverse)", 5, (), _chk_835_chal),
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
        badge = '🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 append、pop、insert、remove 與 reverse 五大神兵方法，串列操控行雲流水！'
    elif total_score >= 80:
        badge = '🥈 卓越冒險者（銀牌徽章 🥈）—— 表現優異，常用串列方法呼叫精準純熟！'
    elif total_score >= 60:
        badge = '🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目微調方法參數與佇列/堆疊邏輯！'
    else:
        badge = '🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 8-3：常用串列方法 —— 自動評分報告")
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
        "unit": "8-3",
        "unit_title": "常用串列方法",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_8_3.py",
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
auto_grade_unit_8_3()

# ==============================================================================
# 🧪 《PythAPCS123》單元 4-6：單行多筆輸入 split() 與 map() —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_4_6.py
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
NOTEBOOK_FILE = "PythAPCS123_4-6_single_line_multiple_inputs_split_map.ipynb"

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



def auto_grade_unit_4_6(env=None):
    import io
    import re
    import copy
    import math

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

    def _is_demo_cell(cell):
        return cell["is_demo"] or "[2] Code 範例區" in _comment_lines(cell["src"])

    def _is_tagged_other(cell, own_tag):
        cm = _comment_lines(cell["src"])
        return any(t != own_tag and t in cm for t in ALL_TAGS)

    def _find_demo_cell(pred):
        return _latest_cell(
            cells,
            lambda cell: _is_demo_cell(cell) and pred(cell),
            include_demo=True,
        )

    def _find_work_cell(own_tag, fallback_pred=None):
        c = _latest_cell(
            cells,
            lambda cell: not _is_demo_cell(cell) and own_tag in _comment_lines(cell["src"]),
        )
        if c is not None:
            return c
        if fallback_pred is None:
            return None
        return _latest_cell(
            cells,
            lambda cell: not _is_demo_cell(cell)
            and not _is_tagged_other(cell, own_tag)
            and fallback_pred(cell),
        )

    def _has_call(tree, name):
        for n in ast.walk(tree):
            if isinstance(n, ast.Call):
                if isinstance(n.func, ast.Name) and n.func.id == name:
                    return True
                if isinstance(n.func, ast.Attribute) and n.func.attr == name:
                    return True
        return False

    def _has_binop(tree, op_type):
        return any(isinstance(n, ast.BinOp) and isinstance(n.op, op_type) for n in ast.walk(tree))

    def _run_io_sandbox(tree, stdin_lines, step_limit=50000):
        """在隔離沙盒執行 AST，攔截 input() 提示字串與 print() 呼叫參數。"""
        lines_list = list(stdin_lines)
        it = iter(lines_list)
        prompts = []
        calls = []
        buf = io.StringIO()

        def _fake_input(prompt=""):
            prompts.append(str(prompt))
            try:
                return next(it)
            except StopIteration:
                raise EOFError("輸入行數不足")

        def _spy_print(*args, sep=" ", end="\n", file=None, flush=False):
            calls.append({"args": args, "sep": sep, "end": end})
            if file is None:
                text = sep.join(str(a) for a in args) + end
                buf.write(text)
            else:
                text = sep.join(str(a) for a in args) + end
                file.write(text)

        steps = [0]

        def _tracer(frame, event, arg):
            if event == "line":
                steps[0] += 1
                if steps[0] > step_limit:
                    raise RuntimeError("程式執行步數超過上限（可能陷入無窮迴圈）")
            return _tracer

        old_stdout = sys.stdout
        old_stdin = sys.stdin
        old_trace = sys.gettrace()
        ns = {"__name__": "__main__", "input": _fake_input, "print": _spy_print}
        sys.stdout = buf
        sys.stdin = io.StringIO("\n".join(lines_list) + "\n")
        try:
            code_obj = compile(copy.deepcopy(tree), "<student>", "exec")
            sys.settrace(_tracer)
            exec(code_obj, ns)
            out_text = buf.getvalue()
            return True, ns, out_text, prompts, calls, ""
        except RecursionError:
            return False, {}, buf.getvalue(), prompts, calls, "超出遞迴深度上限"
        except Exception as exc:
            return False, {}, buf.getvalue(), prompts, calls, f"{type(exc).__name__}: {exc}"
        finally:
            sys.settrace(old_trace)
            sys.stdout = old_stdout
            sys.stdin = old_stdin

    def _nums_in(text):
        return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text)]

    def _has_pure_inputs(prompts, count):
        return len(prompts) == count and all(p == "" for p in prompts)

    def _nonempty_lines(out):
        return [ln.strip() for ln in out.splitlines() if ln.strip()]

    def _used_effective_sep(calls, target_sep=""):
        return any(c["sep"] == target_sep and len(c["args"]) >= 2 for c in calls)

    def _is_int(v):
        return type(v) is int

    def _is_float(v):
        return type(v) is float

    def _is_num(v):
        return type(v) in (int, float)

    def _is_str(v):
        return type(v) is str

    ALL_TAGS = [
        "旗美號星際太空船正在登記本次執行的雙人飛行員代號",
        "超商進貨登記系統",
        "台灣高鐵路線播報系統",
        "旗美文具店收銀系統",
        "幾何小幫手",
        "射擊大賽選手分差分析",
        "學校段考三科成績統計模組",
        "三數全距計算大挑戰",
        "曼哈頓距離",
        "體育競技裁判雙評分系統",
        "健康檢查站",
        "幾何同心圓環面積計算",
        "小旗同學寫了一段程式想要讀入同一行中的三個整數並計算乘積",
        "均分糖果問題",
        "三角形邊長極端差",
    ]

    # --- 4-6-1 ---
    def _chk_461_demo(g):
        c = _find_demo_cell(lambda x: {"demo_last_name", "demo_first_name"} <= x["top_names"])
        if c is None:
            return False, "請執行 4-6-1 範例儲存格（含 demo_last_name 與 demo_first_name）"
        ok, ns, out, _, _, err = _run_io_sandbox(c["tree"], ["陳 大明"])
        if not ok:
            return False, f"範例執行失敗：{err}"
        if not (ns.get("demo_last_name") == "陳" and ns.get("demo_first_name") == "大明" and "str" in out):
            return False, "範例執行結果不符合預期"
        return True, "4-6-1 範例執行成功！"

    def _chk_461_fill(g):
        c = _find_work_cell(ALL_TAGS[0], lambda x: {"pilot1", "pilot2"} <= x["top_names"])
        if c is None:
            return False, "請完成 4-6-1 填空題（input().split() 與印出 pilot2）"
        for inp, p1, p2 in [("Alpha Beta", "Alpha", "Beta"), ("Sky Nova", "Sky", "Nova")]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            if not (len(pr) == 1 and ns.get("pilot1") == p1 and ns.get("pilot2") == p2 and p1 in out and p2 in out):
                return False, f"輸入 {inp!r} 時預期 pilot1={p1!r}, pilot2={p2!r} 且皆有印出"
        return True, "雙人飛行員代號解包正確！"

    def _chk_461_prac(g):
        c = _find_work_cell(ALL_TAGS[1], lambda x: _has_call(x["tree"], "split") and ("➔" in x["unparsed"] or "->" in x["unparsed"]))
        if c is None:
            return False, "請完成 4-6-1 練習題（單行讀入兩水果並交換後以 ➔ 輸出）"
        # AST 驗證確實有變數交換（tuple swap a, b = b, a 或暫存變數交換，封殺僅反序印出）
        def _has_real_swap(tree):
            for st in ast.walk(tree):
                if (
                    isinstance(st, ast.Assign)
                    and len(st.targets) == 1
                    and isinstance(st.targets[0], ast.Tuple)
                    and isinstance(st.value, ast.Tuple)
                    and len(st.targets[0].elts) == 2
                    and len(st.value.elts) == 2
                    and all(isinstance(e, ast.Name) for e in st.targets[0].elts)
                    and all(isinstance(e, ast.Name) for e in st.value.elts)
                ):
                    t0, t1 = st.targets[0].elts[0].id, st.targets[0].elts[1].id
                    v0, v1 = st.value.elts[0].id, st.value.elts[1].id
                    if t0 == v1 and t1 == v0 and t0 != t1:
                        return True
            # 暫存變數 swap：同一組變數出現超過 1 次賦值（讀入後又重新指派彼此）
            counts = {}
            for st in tree.body:
                if isinstance(st, ast.Assign):
                    for t in st.targets:
                        if isinstance(t, ast.Name):
                            counts[t.id] = counts.get(t.id, 0) + 1
                        elif isinstance(t, ast.Tuple):
                            for e in t.elts:
                                if isinstance(e, ast.Name):
                                    counts[e.id] = counts.get(e.id, 0) + 1
            return sum(1 for v in counts.values() if v >= 2) >= 2
        if not _has_real_swap(c["tree"]):
            return False, "請確實使用變數交換（如 item1, item2 = item2, item1 或暫存變數法）對調兩個變數後再輸出！"
        for inp, a, b in [("蘋果 香蕉", "蘋果", "香蕉"), ("西瓜 芭樂", "西瓜", "芭樂")]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            if "item1" in ns and "item2" in ns:
                if not (ns["item1"] == b and ns["item2"] == a):
                    return False, f"未完成變數交換：輸入 {inp!r} 後預期 item1={b!r}, item2={a!r}"
            pat = rf"{re.escape(b)}\s*(?:➔|->)\s*{re.escape(a)}"
            if not (len(pr) == 1 and re.search(pat, out)):
                return False, f"輸入 {inp!r} 時預期輸出「{b} ➔ {a}」"
        return True, "單行雙物品輸入與變數交換完全正確！"

    def _chk_461_chal(g):
        c = _find_work_cell(ALL_TAGS[2], lambda x: _has_call(x["tree"], "split") and "列車行駛路線" in x["unparsed"])
        if c is None:
            return False, "請完成 4-6-1 挑戰題（單行讀入三站名並印出列車行駛路線）"
        for inp, s1, s2, s3 in [("南港 台北 板橋", "南港", "台北", "板橋"), ("台中 嘉義 左營", "台中", "嘉義", "左營")]:
            ok, ns, out, pr, calls, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            pat = rf"{re.escape(s1)}\s*(?:➔|->)\s*{re.escape(s2)}\s*(?:➔|->)\s*{re.escape(s3)}"
            if not (len(pr) == 1 and "列車行駛路線" in out and re.search(pat, out)):
                return False, f"輸入 {inp!r} 時預期輸出「列車行駛路線：{s1} ➔ {s2} ➔ {s3}」"
        return True, "台灣高鐵三站路線播報系統完成！"

    # --- 4-6-2 ---
    def _chk_462_demo(g):
        c = _find_demo_cell(lambda x: {"demo_num1", "demo_num2", "demo_ts046"} <= x["top_names"])
        if c is None:
            return False, "請執行 4-6-2 範例儲存格（含 demo_num1 與 demo_num2）"
        ok, ns, out, _, _, err = _run_io_sandbox(c["tree"], ["15 7"])
        if not ok:
            return False, f"範例執行失敗：{err}"
        if not (ns.get("demo_ts046") == 22 and ns.get("demo_p046") == 105 and "22" in out and "105" in out):
            return False, "範例執行結果不符合預期"
        return True, "4-6-2 範例執行成功！"

    def _chk_462_fill(g):
        c = _find_work_cell(ALL_TAGS[3], lambda x: {"price", "quantity", "tot_prc046"} <= x["top_names"])
        if c is None:
            return False, "請完成 4-6-2 填空題（map(int, input().split())）"
        for inp, p, q, tot in [("15 4", 15, 4, 60), ("28 7", 28, 7, 196)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            if not (len(pr) == 1 and _is_int(ns.get("price")) and ns["price"] == p and _is_int(ns.get("quantity")) and ns["quantity"] == q and _is_int(ns.get("tot_prc046")) and ns["tot_prc046"] == tot and str(tot) in out):
                return False, f"輸入 {inp!r} 時預期 price={p}, quantity={q}, tot_prc046={tot}（皆為 int）"
        return True, "文具店單價與數量整數映射正確！"

    def _chk_462_prac(g):
        c = _find_work_cell(ALL_TAGS[4], lambda x: _has_call(x["tree"], "split") and not _has_call(x["tree"], "abs"))
        if c is None:
            return False, "請完成 4-6-2 練習題（單行讀入長寬，分兩行輸出周長與面積）"
        for inp, peri, ar in [("5 3", "16", "15"), ("12 8", "40", "96")]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            if _nonempty_lines(out) != [peri, ar]:
                return False, f"輸入 {inp!r} 時預期兩行輸出 {peri!r} 與 {ar!r}，實際為 {_nonempty_lines(out)!r}"
        return True, "矩形周長與面積計算完全正確！"

    def _chk_462_chal(g):
        c = _find_work_cell(ALL_TAGS[5], lambda x: _has_call(x["tree"], "split") and ("分差" in x["unparsed"] or "得分差距" in x["unparsed"]))
        if c is None:
            c = _find_work_cell(ALL_TAGS[5], lambda x: _has_call(x["tree"], "split") and _has_call(x["tree"], "abs"))
        if c is None:
            return False, "請完成 4-6-2 挑戰題（單行讀入兩位選手得分，使用 abs 輸出非負差距）"
        for inp, diff in [("98 90", 8), ("85 92", 7), ("77 77", 0)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            nums = _nums_in(out)
            if not (len(pr) == 1 and len(nums) == 1 and abs(nums[0] - diff) < 1e-6):
                return False, f"輸入 {inp!r} 時預期僅輸出唯一非負差距 {diff}，實際輸出：{out!r}"
        return True, "射擊大賽選手分差分析完成！"

    # --- 4-6-3 ---
    def _chk_463_demo(g):
        c = _find_demo_cell(lambda x: {"demo_a", "demo_b", "demo_c", "demo_bggs", "demo_smll"} <= x["top_names"])
        if c is None:
            return False, "請執行 4-6-3 範例儲存格（含 demo_bggs 與 demo_smll）"
        ok, ns, out, _, _, err = _run_io_sandbox(c["tree"], ["18 42 27"])
        if not ok:
            return False, f"範例執行失敗：{err}"
        if not (ns.get("demo_bggs") == 42 and ns.get("demo_smll") == 18 and "24" in out):
            return False, "範例執行結果不符合預期"
        return True, "4-6-3 範例執行成功！"

    def _chk_463_fill(g):
        c = _find_work_cell(ALL_TAGS[6], lambda x: {"chinese", "english", "math", "tot_sc046", "avg_sc"} <= x["top_names"])
        if c is None:
            return False, "請完成 4-6-3 填空題（補齊變數 math 與總分算式）"
        for inp, tot, avg in [("80 90 85", 255, 85), ("70 71 70", 211, 70)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            if not (len(pr) == 1 and _is_int(ns.get("tot_sc046")) and ns["tot_sc046"] == tot and _is_int(ns.get("avg_sc")) and ns["avg_sc"] == avg and str(tot) in out and str(avg) in out):
                return False, f"輸入 {inp!r} 時預期 tot_sc046={tot}, avg_sc={avg}（整數除法 // 3）"
        return True, "段考三科成績解包與總分平均計算正確！"

    def _chk_463_prac(g):
        c = _find_work_cell(ALL_TAGS[7], lambda x: _has_call(x["tree"], "split") and _has_call(x["tree"], "max") and _has_call(x["tree"], "min"))
        if c is None:
            return False, "請完成 4-6-3 練習題（純淨讀入三整數，單行輸出全距 max - min）"
        for inp, exp in [("15 3 28", "25"), ("-10 0 50", "60"), ("5 5 5", "0")]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            if not _has_pure_inputs(pr, 1):
                return False, "OJ 純淨輸出題禁止在 input() 括號內放提示文字！"
            if _nonempty_lines(out) != [exp]:
                return False, f"輸入 {inp!r} 時預期唯一輸出 {exp!r}，實際為 {out!r}"
        return True, "單行三整數全距純淨輸出正確！"

    def _chk_463_chal(g):
        c = _find_work_cell(ALL_TAGS[8], lambda x: _has_call(x["tree"], "split") and _has_call(x["tree"], "abs"))
        if c is None:
            return False, "請完成 4-6-3 挑戰題（單行讀入 x1, y1, x2, y2 並輸出曼哈頓距離）"
        for inp, exp in [("1 2 4 6", 7), ("-3 5 2 -4", 14), ("10 10 10 10", 0)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            nums = _nums_in(out)
            if not (len(pr) == 1 and len(nums) == 1 and abs(nums[0] - exp) < 1e-6):
                return False, f"輸入 {inp!r} 時預期僅輸出唯一曼哈頓距離 {exp}，實際輸出：{out!r}"
        return True, "APCS 曼哈頓距離計算完全正確！"

    # --- 4-6-4 ---
    def _chk_464_demo(g):
        c = _find_demo_cell(lambda x: {"demo_a", "demo_b", "demo_hypt"} <= x["top_names"])
        if c is None:
            return False, "請執行 4-6-4 範例儲存格（含 demo_hypt）"
        ok, ns, out, _, _, err = _run_io_sandbox(c["tree"], ["3.0 4.0"])
        if not ok:
            return False, f"範例執行失敗：{err}"
        if not (_is_float(ns.get("demo_hypt")) and abs(ns["demo_hypt"] - 5.0) < 1e-6 and "5.0" in out):
            return False, "範例執行結果不符合預期"
        return True, "4-6-4 範例執行成功！"

    def _chk_464_fill(g):
        c = _find_work_cell(ALL_TAGS[9], lambda x: {"score1", "score2", "avg_score"} <= x["top_names"])
        if c is None:
            return False, "請完成 4-6-4 填空題（map(float, input().split()) 與平均分數）"
        for inp, s1, s2, avg in [("8.5 9.5", 8.5, 9.5, 9.0), ("7.2 8.8", 7.2, 8.8, 8.0)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            if not (len(pr) == 1 and _is_float(ns.get("score1")) and _is_float(ns.get("score2")) and abs(ns.get("avg_score", -1) - avg) < 1e-6 and str(avg) in out):
                return False, f"輸入 {inp!r} 時預期平均分數 {avg}（float）"
        return True, "雙裁判浮點數評分系統正確！"

    def _chk_464_prac(g):
        c = _find_work_cell(ALL_TAGS[10], lambda x: _has_call(x["tree"], "split") and "float" in x["unparsed"] and "3.14" not in x["unparsed"] and "pi" not in x["unparsed"])
        if c is None:
            return False, "請完成 4-6-4 練習題（單行讀入身高與體重，輸出 BMI）"
        for inp, exp in [("1.8 72.0", 72.0 / 3.24), ("1.6 51.2", 20.0)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            nums = _nums_in(out)
            if not (len(pr) == 1 and len(nums) == 1 and abs(nums[0] - exp) < 0.05):
                return False, f"輸入 {inp!r} 時預期僅輸出唯一 BMI≈{exp:.2f}，實際輸出：{out!r}"
        return True, "健康檢查站單行 BMI 計算完全正確！"

    def _chk_464_chal(g):
        c = _find_work_cell(ALL_TAGS[11], lambda x: _has_call(x["tree"], "split") and "float" in x["unparsed"] and ("3.14" in x["unparsed"] or "pi" in x["unparsed"]))
        if c is None:
            return False, "請完成 4-6-4 挑戰題（單行讀入大圓與小圓半徑，計算同心圓環面積）"
        for inp, r_big, r_sml in [("5.0 3.0", 5.0, 3.0), ("10.0 6.0", 10.0, 6.0)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            exp_exact = math.pi * (r_big ** 2 - r_sml ** 2)
            nums = _nums_in(out)
            if not (len(pr) == 1 and len(nums) == 1 and abs(nums[0] - exp_exact) < 0.2):
                return False, f"輸入 {inp!r} 時預期僅輸出唯一圓環面積≈{exp_exact:.3f}，實際輸出：{out!r}"
        return True, "幾何同心圓環面積計算完成！"

    # --- 4-6-5 ---
    def _chk_465_demo(g):
        c = _find_demo_cell(lambda x: {"demo_x", "demo_y", "demo_z", "demo_a046"} <= x["top_names"])
        if c is None:
            return False, "請執行 4-6-5 範例儲存格（含 demo_a046）"
        ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], ["11 35 22"])
        if not ok:
            return False, f"範例執行失敗：{err}"
        if not (_has_pure_inputs(pr, 1) and _nonempty_lines(out) == ["35"]):
            return False, "範例須為純淨讀入且唯一輸出 35"
        return True, "4-6-5 範例執行成功！"

    def _chk_465_fill(g):
        c = _find_work_cell(ALL_TAGS[12], lambda x: {"n1", "n2", "n3", "tot_prdc"} <= x["top_names"])
        if c is None:
            return False, "請完成 4-6-5 填空題（修復 map(int, input().split()) 計算三數乘積）"
        for inp, exp in [("2 3 4", 24), ("5 6 7", 210)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            if not (len(pr) == 1 and _is_int(ns.get("n1")) and _is_int(ns.get("tot_prdc")) and ns["tot_prdc"] == exp and str(exp) in out):
                return False, f"輸入 {inp!r} 時預期 tot_prdc={exp}（int）"
        return True, "三數乘積程式除錯特訓完成！"

    def _chk_465_prac(g):
        c = _find_work_cell(ALL_TAGS[13], lambda x: _has_call(x["tree"], "split") and _has_binop(x["tree"], ast.FloorDiv) and _has_binop(x["tree"], ast.Mod))
        if c is None:
            return False, "請完成 4-6-5 練習題（純淨讀入 candies 與 students，兩行輸出 // 與 %）"
        for inp, exp_lines in [("100 7", ["14", "2"]), ("50 10", ["5", "0"]), ("7 10", ["0", "7"])]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            if not _has_pure_inputs(pr, 1):
                return False, "APCS 純淨題禁止在 input() 括號內填寫任何提示文字！"
            if _nonempty_lines(out) != exp_lines:
                return False, f"輸入 {inp!r} 時預期兩行 {exp_lines!r}，實際為 {_nonempty_lines(out)!r}"
        return True, "均分糖果問題純淨輸出完全正確！"

    def _chk_465_chal(g):
        c = _find_work_cell(ALL_TAGS[14], lambda x: _has_call(x["tree"], "split") and _has_call(x["tree"], "max") and _has_call(x["tree"], "min"))
        if c is None:
            return False, "請完成 4-6-5 挑戰題（純淨讀入三角形三邊長並單行輸出 max - min）"
        for inp, exp in [("3 4 5", "2"), ("10 10 10", "0"), ("12 5 13", "8")]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            if not _has_pure_inputs(pr, 1):
                return False, "APCS 純淨題禁止在 input() 括號內填寫任何提示文字！"
            if _nonempty_lines(out) != [exp]:
                return False, f"輸入 {inp!r} 時預期唯一輸出 {exp!r}，實際為 {out!r}"
        return True, "三角形邊長極端差純淨輸出完成！"

    test_cases = [
        ("4-6-1", "範例題", "範例：input().split() 空白切割解包", 5, ("demo_last_name", "demo_first_name"), _chk_461_demo),
        ("4-6-1", "填空題", "雙人飛行員代號解包", 5, ("pilot1", "pilot2"), _chk_461_fill),
        ("4-6-1", "練習題", "超商進貨單行雙物品輸入與交換", 5, ("item1", "item2"), _chk_461_prac),
        ("4-6-1", "挑戰題", "台灣高鐵三站名單行輸入與播報", 5, ("station1", "station2", "station3"), _chk_461_chal),

        ("4-6-2", "範例題", "範例：map(int, input().split()) 運算", 5, ("demo_num1", "demo_num2"), _chk_462_demo),
        ("4-6-2", "填空題", "文具店單價與數量整數映射", 5, ("price", "quantity", "tot_prc046"), _chk_462_fill),
        ("4-6-2", "練習題", "矩形長寬單行讀取與周長面積", 5, ("length", "width"), _chk_462_prac),
        ("4-6-2", "挑戰題", "射擊大賽選手得分分差分析", 5, ("score1", "score2"), _chk_462_chal),

        ("4-6-3", "範例題", "範例：單行三整數極值與全距", 5, ("demo_bggs", "demo_smll"), _chk_463_demo),
        ("4-6-3", "填空題", "段考三科成績解包與總分平均", 5, ("chinese", "math", "tot_sc046"), _chk_463_fill),
        ("4-6-3", "練習題", "單行三整數讀入與全距計算 (OJ)", 5, (), _chk_463_prac),
        ("4-6-3", "挑戰題", "APCS 座標曼哈頓距離計算", 5, ("x1", "x2"), _chk_463_chal),

        ("4-6-4", "範例題", "範例：map(float, input().split()) 斜邊長", 5, ("demo_hypt",), _chk_464_demo),
        ("4-6-4", "填空題", "雙裁判評分浮點數映射", 5, ("score1", "score2", "avg_score"), _chk_464_fill),
        ("4-6-4", "練習題", "健康檢查站單行 BMI 計算", 5, ("height", "weight"), _chk_464_prac),
        ("4-6-4", "挑戰題", "幾何同心圓環面積計算", 5, (), _chk_464_chal),

        ("4-6-5", "範例題", "範例：APCS 純淨單行讀入三數最大值", 5, ("demo_a046",), _chk_465_demo),
        ("4-6-5", "填空題", "三數乘積程式除錯特訓", 5, ("n1", "n2", "n3", "tot_prdc"), _chk_465_fill),
        ("4-6-5", "練習題", "APCS 模擬實作：均分糖果問題", 5, ("candies", "students"), _chk_465_prac),
        ("4-6-5", "挑戰題", "APCS 模擬實作：三角形邊長極端差", 5, (), _chk_465_chal),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 split() 與 map() 單行多筆輸入，APCS 讀測資快又穩！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，單行切分與型別映射觀念清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 4-6：單行多筆輸入 split() 與 map() —— 自動評分報告")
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
        "unit": "4-6",
        "unit_title": "單行多筆輸入 split() 與 map()",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_4_6.py",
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
auto_grade_unit_4_6()

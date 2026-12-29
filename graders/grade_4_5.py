# ==============================================================================
# 🧪 《PythAPCS123》單元 4-5：標準輸入 input() 基本讀取 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_4_5.py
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
NOTEBOOK_FILE = "PythAPCS123_4-5_standard_input_input.ipynb"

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



def auto_grade_unit_4_5(env=None):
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
        "旗美天文觀測站需要記錄今晚觀測到的主要星座名稱",
        "圖書館智慧借書登記模組",
        "傳奇公會勇者報到系統",
        "旗美電競擂台賽",
        "正方形農場圍籬與土地面積計算器",
        "智慧零錢硬幣兌換機",
        "健康體適能檢測",
        "氣象觀測站溫標轉換模組",
        "精品百貨 VIP 購物折扣收銀計算系統",
        "超商收銀結帳系統",
        "雙數運算分析儀",
        "資訊學科能力競賽",
        "準備提交 APCS 線上題庫練習題",
        "兩數之差的絕對值距離",
        "三數極端全距計算",
    ]

    # --- 4-5-1 ---
    def _chk_451_demo(g):
        c = _find_demo_cell(lambda x: "demo_pn045" in x["top_names"])
        if c is None:
            return False, "請執行 4-5-1 範例儲存格（含 demo_pn045 = input()）"
        ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], ["小明"])
        if not ok:
            return False, f"範例執行失敗：{err}"
        if not (_is_str(ns.get("demo_pn045")) and ns["demo_pn045"] == "小明" and "小明" in out and "str" in out):
            return False, "範例執行結果不符合預期，請確認是否保留原本範例程式並完整執行"
        return True, "4-5-1 範例執行成功！"

    def _chk_451_fill(g):
        c = _find_work_cell(ALL_TAGS[0], lambda x: "cnst" in x["top_names"])
        if c is None:
            return False, "請完成 4-5-1 填空題（補齊 input 與 cnst）並按下播放鍵執行"
        for s in ("獵戶座", "仙后座"):
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [s])
            if not ok:
                return False, f"執行錯誤：{err}"
            if not (len(pr) == 1 and _is_str(ns.get("cnst")) and ns["cnst"] == s and "觀測日誌" in out and s in out):
                return False, f"輸入 {s!r} 時 cnst={ns.get('cnst')!r} 或輸出未包含星座名稱與「觀測日誌」"
        return True, "字串輸入與觀測日誌輸出正確！"

    def _chk_451_prac(g):
        c = _find_work_cell(ALL_TAGS[1], lambda x: _has_call(x["tree"], "input") and "借閱手續完成" in x["unparsed"])
        if c is None:
            return False, "請完成 4-5-1 練習題（讀入書名並印出「借閱手續完成！您本次借閱的書籍是： ...」）"
        for s, forbidden in (("小王子", "哈利波特"), ("哈利波特", "小王子")):
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [s])
            if not ok:
                return False, f"執行錯誤：{err}"
            if not (len(pr) == 1 and "借閱手續完成" in out and s in out and forbidden not in out):
                return False, f"輸入 {s!r} 時輸出未正確包含「借閱手續完成」與書名 {s!r}（且不得同時硬印他組書名）"
        return True, "圖書館智慧借書通知完全正確！"

    def _chk_451_chal(g):
        c = _find_work_cell(ALL_TAGS[2], lambda x: _has_call(x["tree"], "input") and "歡迎傳奇勇者" in x["unparsed"])
        if c is None:
            return False, "請完成 4-5-1 挑戰題（讀入稱號、兩條星號線、公會公告與 type() 驗證）"
        for s in ("蒼穹劍聖", "星辰法師"):
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [s])
            if not ok:
                return False, f"執行錯誤：{err}"
            star_lines = [ln for ln in out.splitlines() if ln.strip().count("*") >= 10]
            if not (len(pr) == 1 and len(star_lines) >= 2 and "歡迎傳奇勇者" in out and s in out and "str" in out):
                return False, f"輸入 {s!r} 時需含 2 條以上星號裝飾線、歡迎傳奇勇者公告、稱號與 type() 顯示 str"
        return True, "傳奇公會勇者報到系統完成！"

    # --- 4-5-2 ---
    def _chk_452_demo(g):
        c = _find_demo_cell(lambda x: "demo_icnt" in x["top_names"] and "demo_tprc" in x["top_names"])
        if c is None:
            return False, "請執行 4-5-2 範例儲存格（含 demo_icnt 與 demo_tprc）"
        ok, ns, out, _, _, err = _run_io_sandbox(c["tree"], ["4"])
        if not ok:
            return False, f"範例執行失敗：{err}"
        if not (_is_int(ns.get("demo_icnt")) and ns["demo_icnt"] == 4 and ns.get("demo_tprc") == 180 and "180" in out):
            return False, "範例執行結果不符合預期，請確認是否保留原本範例程式並執行"
        return True, "4-5-2 範例執行成功！"

    def _chk_452_fill(g):
        c = _find_work_cell(ALL_TAGS[3], lambda x: {"initial_hp", "heal_hp", "current_hp"} <= x["top_names"])
        if c is None:
            return False, "請完成 4-5-2 填空題（heal_hp = int(input())）並按下播放鍵執行"
        for inp, eh, ec in [("30", 30, 180), ("75", 75, 225)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            if not (len(pr) == 1 and _is_int(ns.get("heal_hp")) and ns["heal_hp"] == eh and _is_int(ns.get("current_hp")) and ns["current_hp"] == ec and str(ec) in out):
                return False, f"輸入 {inp} 時預期 heal_hp={eh}, current_hp={ec}（皆為 int）"
        return True, "神聖仙丹整數轉型計算正確！"

    def _chk_452_prac(g):
        c = _find_work_cell(ALL_TAGS[4], lambda x: _has_call(x["tree"], "input") and "正方形農場邊長" in x["unparsed"])
        if c is None:
            return False, "請完成 4-5-2 練習題（讀入邊長並輸出正方形農場邊長、圍籬總長度與面積）"
        for inp, s, peri, ar in [("6", 6, 24, 36), ("15", 15, 60, 225)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            lines = _nonempty_lines(out)
            if not (len(pr) == 1 and len(lines) >= 2 and str(s) in lines[0] and str(peri) in lines[1] and str(ar) in lines[1]):
                return False, f"輸入 {inp} 時第一行需含邊長 {s}，第二行需含周長 {peri} 與面積 {ar}"
        return True, "正方形農場圍籬與面積計算正確！"

    def _chk_452_chal(g):
        c = _find_work_cell(ALL_TAGS[5], lambda x: _has_call(x["tree"], "input") and "兌換" in x["unparsed"])
        if c is None:
            return False, "請完成 4-5-2 挑戰題（智慧零錢硬幣兌換機：以 // 與 % 計算 50/10/5/1 元）"
        if not (_has_binop(c["tree"], ast.FloorDiv) and _has_binop(c["tree"], ast.Mod)):
            return False, "請使用整數除法 // 與取餘數 % 計算各面額硬幣數量"
        for inp, exp, forbidden in [("187", (187, 3, 3, 1, 2), "93"), ("93", (93, 1, 4, 0, 3), "187")]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            m_tot, c50, c10, c5, c1 = exp
            lines = _nonempty_lines(out)
            if not (
                len(pr) == 1
                and len(lines) >= 2
                and str(m_tot) in lines[0]
                and forbidden not in out
                and len(re.findall(r"50\s*元", lines[1])) == 1
                and re.search(rf"50\s*元\s*{c50}\s*枚", lines[1])
                and re.search(rf"10\s*元\s*{c10}\s*枚", lines[1])
                and re.search(rf"5\s*元\s*{c5}\s*枚", lines[1])
                and re.search(rf"1\s*元\s*{c1}\s*枚", lines[1])
            ):
                return False, f"輸入 {inp} 時預期唯一換得：50元 {c50} 枚、10元 {c10} 枚、5元 {c5} 枚、1元 {c1} 枚（勿同時硬印多組答案）"
        return True, "智慧零錢硬幣兌換機完全正確！"

    # --- 4-5-3 ---
    def _chk_453_demo(g):
        c = _find_demo_cell(lambda x: "demo_rds" in x["top_names"] and "demo_crcm" in x["top_names"])
        if c is None:
            return False, "請執行 4-5-3 範例儲存格（含 demo_rds 與 demo_crcm）"
        ok, ns, out, _, _, err = _run_io_sandbox(c["tree"], ["4.5"])
        if not ok:
            return False, f"範例執行失敗：{err}"
        if not (_is_float(ns.get("demo_rds")) and "28.27" in out and "63.62" in out):
            return False, "範例執行結果不符合預期，請確認是否保留原本範例程式並執行"
        return True, "4-5-3 範例執行成功！"

    def _chk_453_fill(g):
        c = _find_work_cell(ALL_TAGS[6], lambda x: {"weight_kg", "height_m", "bmi"} <= x["top_names"])
        if c is None:
            return False, "請完成 4-5-3 填空題（height_m = float(input())）並按下播放鍵執行"
        for inp, eh, eb in [("1.65", 1.65, 20.2), ("1.80", 1.80, 16.98)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            if not (len(pr) == 1 and _is_float(ns.get("height_m")) and abs(ns["height_m"] - eh) < 1e-6 and _is_num(ns.get("bmi")) and abs(ns["bmi"] - eb) < 0.02 and f"{eb}" in out):
                return False, f"輸入 {inp} 時預期 height_m={eh}, BMI≈{eb}"
        return True, "身高浮點數讀取與 BMI 計算正確！"

    def _chk_453_prac(g):
        c = _find_work_cell(ALL_TAGS[7], lambda x: _has_call(x["tree"], "input") and ("°F" in x["unparsed"] or "華氏" in x["unparsed"]))
        if c is None:
            return False, "請完成 4-5-3 練習題（讀入攝氏溫度並輸出華氏溫度）"
        for inp, ec, ef in [("25.0", 25.0, 77.0), ("36.5", 36.5, 97.7)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            lines = _nonempty_lines(out)
            if not (len(pr) == 1 and len(lines) >= 2 and str(ec) in lines[0] and str(ef) in lines[1]):
                return False, f"輸入 {inp} 時第一行需含 {ec}，第二行需含 {ef}"
        return True, "攝氏轉華氏溫標轉換完全正確！"

    def _chk_453_chal(g):
        c = _find_work_cell(ALL_TAGS[8], lambda x: _has_call(x["tree"], "input") and "現省" in x["unparsed"])
        if c is None:
            return False, "請完成 4-5-3 挑戰題（精品百貨 VIP 折扣收銀計算系統，需使用 sep=''）"
        for inp, pay, save, forb in [("0.8", 3840, 960, ("3600", "1200")), ("0.75", 3600, 1200, ("3840", "960"))]:
            ok, ns, out, pr, calls, err = _run_io_sandbox(c["tree"], [inp])
            if not ok:
                return False, f"執行錯誤：{err}"
            if not (
                len(pr) == 1
                and _used_effective_sep(calls, "")
                and "4800" in out
                and f"{pay}" in out
                and f"{save}" in out
                and all(f not in out for f in forb)
            ):
                return False, f"輸入 {inp} 時需使用有效 sep='' 並僅輸出原價 4800、特價 {pay}、現省 {save}（勿同時硬印多組答案）"
        return True, "精品百貨 VIP 折扣收銀計算完成！"

    # --- 4-5-4 ---
    def _chk_454_demo(g):
        c = _find_demo_cell(lambda x: "demo_rlen" in x["top_names"] and "demo_rct_w" in x["top_names"])
        if c is None:
            return False, "請執行 4-5-4 範例儲存格（含 demo_rlen 與 demo_rct_w）"
        ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], ["5", "3"])
        if not ok:
            return False, f"範例執行失敗：{err}"
        if not (len(pr) == 2 and ns.get("demo_prmt") == 16 and ns.get("demo_ar045") == 15 and "16" in out and "15" in out):
            return False, "範例執行結果不符合預期，請確認是否保留原本範例程式並執行"
        return True, "4-5-4 範例執行成功！"

    def _chk_454_fill(g):
        c = _find_work_cell(ALL_TAGS[9], lambda x: {"item_name", "prc", "cnt045", "tot_amnt"} <= x["top_names"])
        if c is None:
            return False, "請完成 4-5-4 填空題（三行循序讀取並計算 tot_amnt）"
        for inp, nm, p, q, tot in [(["紅茶", "25", "4"], "紅茶", 25, 4, 100), (["飯糰", "38", "3"], "飯糰", 38, 3, 114)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            if not (len(pr) == 3 and _is_str(ns.get("item_name")) and ns["item_name"] == nm and _is_int(ns.get("prc")) and ns["prc"] == p and _is_int(ns.get("cnt045")) and ns["cnt045"] == q and _is_int(ns.get("tot_amnt")) and ns["tot_amnt"] == tot and str(tot) in out):
                return False, f"輸入 {inp} 時預期 item_name={nm!r}, prc={p}, cnt045={q}, tot_amnt={tot}"
        return True, "超商商品三行讀取與總額計算正確！"

    def _chk_454_prac(g):
        c = _find_work_cell(ALL_TAGS[10], lambda x: _has_call(x["tree"], "input") and "兩數為" in x["unparsed"])
        if c is None:
            return False, "請完成 4-5-4 練習題（雙數運算分析儀：輸出兩數、和差積、商與餘數）"
        for inp, n1, n2 in [(["20", "6"], 20, 6), (["35", "8"], 35, 8)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            lines = _nonempty_lines(out)
            if len(pr) != 2 or len(lines) < 3:
                return False, f"輸入 {inp} 時需讀取 2 行並輸出 3 行統計結果"
            l0, l1, l2 = lines[0], lines[1], lines[2]
            if not (str(n1) in l0 and str(n2) in l0 and str(n1 + n2) in l1 and str(n1 - n2) in l1 and str(n1 * n2) in l1 and str(n1 // n2) in l2 and str(n1 % n2) in l2):
                return False, f"輸入 {inp} 時輸出數值不符，預期和={n1+n2} 差={n1-n2} 積={n1*n2} 商={n1//n2} 餘={n1%n2}"
        return True, "雙數四則運算分析儀完全正確！"

    def _chk_454_chal(g):
        c = _find_work_cell(ALL_TAGS[11], lambda x: _has_call(x["tree"], "input") and "加權總成績" in x["unparsed"])
        if c is None:
            return False, "請完成 4-5-4 挑戰題（連續四行讀取選手資料並輸出加權總成績）"
        for inp, nm, tot, w in [(["小美", "80", "90", "2"], "小美", 260, 2), (["大明", "70", "85", "3"], "大明", 325, 3)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            lines = _nonempty_lines(out)
            if not (len(pr) == 4 and len(lines) >= 2 and nm in lines[0] and str(tot) in lines[1] and str(w) in lines[1]):
                return False, f"輸入 {inp} 時需讀取 4 行，第一行含姓名 {nm}，第二行含加權總分 {tot} 與倍率 {w}"
        return True, "競賽選手總分加權計算模組完成！"

    # --- 4-5-5（嚴格純淨輸入：all prompt == ""）---
    def _chk_455_demo(g):
        c = _find_demo_cell(lambda x: "demo_sc045" in x["top_names"] and "demo_sb045" in x["top_names"])
        if c is None:
            return False, "請執行 4-5-5 範例儲存格（含 demo_sc045 與 demo_sb045）"
        ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], ["12", "30"])
        if not ok:
            return False, f"範例執行失敗：{err}"
        if not (_has_pure_inputs(pr, 2) and _nonempty_lines(out) == ["42"]):
            return False, "範例須為純淨輸入（input 括號空白）且唯一輸出 42"
        return True, "4-5-5 範例執行成功！"

    def _chk_455_fill(g):
        c = _find_work_cell(ALL_TAGS[12], lambda x: {"nm1045", "nm2045"} <= x["top_names"])
        if c is None:
            return False, "請完成 4-5-5 填空題（純淨 int(input()) 讀入兩數並輸出 max）"
        for inp, exp in [(["18", "42"], "42"), (["99", "17"], "99")]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            if not _has_pure_inputs(pr, 2):
                return False, "APCS 純淨題禁止在 input() 括號內填寫任何提示文字！"
            if _nonempty_lines(out) != [exp]:
                return False, f"輸入 {inp} 時預期唯一輸出 {exp!r}，實際為 {out!r}"
        return True, "APCS 純淨讀入求較大者完全正確！"

    def _chk_455_prac(g):
        c = _find_work_cell(ALL_TAGS[13], lambda x: _has_call(x["tree"], "input") and _has_call(x["tree"], "abs"))
        if c is None:
            return False, "請完成 4-5-5 練習題（純淨讀入兩整數並直接輸出兩數之差的絕對值）"
        for inp, exp in [(["15", "40"], "25"), (["100", "70"], "30"), (["-5", "12"], "17")]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            if not _has_pure_inputs(pr, 2):
                return False, "APCS 純淨題禁止在 input() 括號內填寫任何提示文字！"
            if _nonempty_lines(out) != [exp]:
                return False, f"輸入 {inp} 時預期唯一輸出 {exp!r}，實際為 {out!r}"
        return True, "兩數之差的絕對值純淨輸出正確！"

    def _chk_455_chal(g):
        c = _find_work_cell(ALL_TAGS[14], lambda x: _has_call(x["tree"], "input") and _has_call(x["tree"], "max") and _has_call(x["tree"], "min"))
        if c is None:
            return False, "請完成 4-5-5 挑戰題（純淨讀入三整數並直接輸出全距 max - min）"
        for inp, exp in [(["10", "50", "25"], "40"), (["-8", "3", "12"], "20"), (["7", "7", "7"], "0")]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            if not _has_pure_inputs(pr, 3):
                return False, "APCS 純淨題禁止在 input() 括號內填寫任何提示文字！"
            if _nonempty_lines(out) != [exp]:
                return False, f"輸入 {inp} 時預期唯一輸出 {exp!r}，實際為 {out!r}"
        return True, "三數極端全距純淨輸出完全正確！"

    test_cases = [
        ("4-5-1", "範例題", "範例：input() 讀入與字串型態驗證", 5, ("demo_pn045",), _chk_451_demo),
        ("4-5-1", "填空題", "標準輸入 input() 讀入星座名稱 (cnst)", 5, ("cnst",), _chk_451_fill),
        ("4-5-1", "練習題", "圖書館智慧借書通知", 5, ("book_title",), _chk_451_prac),
        ("4-5-1", "挑戰題", "傳奇公會勇者報到系統", 5, ("title",), _chk_451_chal),

        ("4-5-2", "範例題", "範例：int(input()) 整數讀入與總額計算", 5, ("demo_icnt", "demo_tprc"), _chk_452_demo),
        ("4-5-2", "填空題", "神聖仙丹整數轉型 int(input())", 5, ("heal_hp", "current_hp"), _chk_452_fill),
        ("4-5-2", "練習題", "正方形農場圍籬與面積計算器", 5, ("side",), _chk_452_prac),
        ("4-5-2", "挑戰題", "智慧零錢硬幣兌換機", 5, ("total_money",), _chk_452_chal),

        ("4-5-3", "範例題", "範例：float(input()) 與圓形幾何計算", 5, ("demo_rds", "demo_crcm", "demo_ar"), _chk_453_demo),
        ("4-5-3", "填空題", "身高浮點數 float(input()) 與 BMI", 5, ("height_m", "bmi"), _chk_453_fill),
        ("4-5-3", "練習題", "攝氏轉華氏溫標轉換", 5, ("c", "f"), _chk_453_prac),
        ("4-5-3", "挑戰題", "精品百貨 VIP 折扣收銀計算", 5, ("discount_rate",), _chk_453_chal),

        ("4-5-4", "範例題", "範例：連續兩行整數讀入長方形長寬", 5, ("demo_rlen", "demo_rct_w"), _chk_454_demo),
        ("4-5-4", "填空題", "超商商品三行讀取與總額計算", 5, ("item_name", "prc", "cnt045", "tot_amnt"), _chk_454_fill),
        ("4-5-4", "練習題", "雙數四則運算分析儀", 5, ("num1", "num2"), _chk_454_prac),
        ("4-5-4", "挑戰題", "競賽選手總分加權計算模組", 5, ("candidate_name",), _chk_454_chal),

        ("4-5-5", "範例題", "範例：APCS 純淨讀入兩整數相加", 5, ("demo_sc045", "demo_sb045"), _chk_455_demo),
        ("4-5-5", "填空題", "APCS 純淨讀入求較大者 (max)", 5, ("nm1045", "nm2045"), _chk_455_fill),
        ("4-5-5", "練習題", "APCS 規格模擬：兩數差的絕對值", 5, ("diff_a", "diff_b"), _chk_455_prac),
        ("4-5-5", "挑戰題", "APCS 規格模擬：三數極端全距", 5, ("range_a", "range_b", "range_c"), _chk_455_chal),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 input() 標準輸入與型別轉換，考場讀檔零失誤！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，標準輸入與數值轉型觀念清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 4-5：標準輸入 input() 基本讀取 —— 自動評分報告")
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
        "unit": "4-5",
        "unit_title": "標準輸入 input() 基本讀取",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_4_5.py",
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
auto_grade_unit_4_5()

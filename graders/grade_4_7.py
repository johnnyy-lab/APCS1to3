# ==============================================================================
# 🧪 《PythAPCS123》單元 4-7：多行固定筆數讀取 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_4_7.py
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
NOTEBOOK_FILE = "PythAPCS123_4-7_multiline_fixed_inputs.ipynb"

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



def auto_grade_unit_4_7(env=None):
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
        "物流倉儲管理系統需要計算標準長方體紙箱的容積與表面積",
        "射箭選拔賽計分系統",
        "健康計步大挑戰",
        "數位銀行建立新戶定存試算系統",
        "校園百米短跑體能測驗登記",
        "星光咖啡館外帶點餐結帳單",
        "百貨周年慶結帳優惠折抵系統",
        "APCS 模擬測驗評分指標",
        "遊樂園雙人套票計費",
        "外接矩形",
        "物流派送無人機航程計算",
        "兩點連線的中點與外接正方形",
        "運動會兩隊",
        "冒險者戰鬥結算",
        "文具批發採購三行結算",
    ]

    # --- 4-7-1 ---
    def _chk_471_demo(g):
        c = _find_demo_cell(lambda x: {"demo_tmrnn", "demo_tmpnn", "demo_tevnn"} <= x["top_names"])
        if c is None:
            return False, "請執行 4-7-1 範例儲存格（含三時段氣溫統計）"
        ok, ns, out, _, _, err = _run_io_sandbox(c["tree"], ["18", "28", "22"])
        if not ok:
            return False, f"範例執行失敗：{err}"
        if not (ns.get("demo_ttmp") == 68 and ns.get("demo_atmp") == 22 and ns.get("demo_trng") == 10):
            return False, "範例執行結果不符合預期"
        return True, "4-7-1 範例執行成功！"

    def _chk_471_fill(g):
        c = _find_work_cell(ALL_TAGS[0], lambda x: ({"box_len", "w", "height", "volume", "srfc_ar"} <= x["top_names"]) or ({"len", "w", "height", "volume", "srfc_ar"} <= x["top_names"]))
        if c is None:
            return False, "請完成 4-7-1 填空題（補齊 w 與表面積公式）"
        for inp, vol, sar in [(["2", "3", "4"], 24, 52), (["5", "6", "7"], 210, 214)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            if not (len(pr) == 3 and _is_int(ns.get("volume")) and ns["volume"] == vol and _is_int(ns.get("srfc_ar")) and ns["srfc_ar"] == sar and str(vol) in out and str(sar) in out):
                return False, f"輸入 {inp} 時預期 volume={vol}, srfc_ar={sar}"
        return True, "紙箱長寬高三行讀入與表面積計算正確！"

    def _chk_471_prac(g):
        c = _find_work_cell(ALL_TAGS[1], lambda x: _has_call(x["tree"], "input") and _has_call(x["tree"], "max") and _has_call(x["tree"], "min"))
        if c is None:
            return False, "請完成 4-7-1 練習題（射箭三輪得分：第一行「總分 最高分」，第二行「穩定度」）"
        for inp, l0, l1 in [(["9", "10", "8"], ["27", "10"], "2"), (["10", "10", "10"], ["30", "10"], "0"), (["5", "12", "7"], ["24", "12"], "7")]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            lines = _nonempty_lines(out)
            if not (len(pr) == 3 and len(lines) == 2 and lines[0].split() == l0 and lines[1] == l1):
                return False, f"輸入 {inp} 時預期兩行 {' '.join(l0)!r} 與 {l1!r}，實際為 {lines!r}"
        return True, "射箭選拔賽三輪得分與穩定度計算正確！"

    def _chk_471_chal(g):
        c = _find_work_cell(ALL_TAGS[2], lambda x: _has_call(x["tree"], "input") and _has_call(x["tree"], "max") and _has_call(x["tree"], "min"))
        if c is None:
            return False, "請完成 4-7-1 挑戰題（連續四天步數：三行輸出總步數、「最高,最低」、差距）"
        for inp, l0, hi, lo, diff in [(["5000", "8200", "6400", "7400"], "27000", "8200", "5000", "3200"), (["1000", "1000", "3500", "2500"], "8000", "3500", "1000", "2500")]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            lines = _nonempty_lines(out)
            if not (len(pr) == 4 and len(lines) == 3 and lines[0] == l0 and re.fullmatch(rf"{hi}\s*,\s*{lo}", lines[1]) and lines[2] == diff):
                return False, f"輸入 {inp} 時預期三行 {l0} / {hi},{lo} / {diff}，實際為 {lines!r}"
        return True, "健走四天步數與極端差距統計完成！"

    # --- 4-7-2 ---
    def _chk_472_demo(g):
        c = _find_demo_cell(lambda x: {"demo_pn047", "demo_plvl", "demo_cmltp"} <= x["top_names"])
        if c is None:
            return False, "請執行 4-7-2 範例儲存格（含冒險者角色檔案）"
        ok, ns, out, _, _, err = _run_io_sandbox(c["tree"], ["亞瑟", "10", "1.5"])
        if not ok:
            return False, f"範例執行失敗：{err}"
        if not (ns.get("demo_bspwr") == 1000 and abs(ns.get("demo_fpwr", 0) - 1500.0) < 1e-6):
            return False, "範例執行結果不符合預期"
        return True, "4-7-2 範例執行成功！"

    def _chk_472_fill(g):
        c = _find_work_cell(ALL_TAGS[3], lambda x: {"acc_name", "principal", "annl_rt", "interest", "tot_blnc"} <= x["top_names"])
        if c is None:
            return False, "請完成 4-7-2 填空題（補齊 input()、float(input()) 與利息公式）"
        for inp, nm, ei, eb in [(["小明", "10000", "2.5"], "小明", 250.0, 10250.0), (["小華", "20000", "1.8"], "小華", 360.0, 20360.0)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            if not (len(pr) == 3 and _is_str(ns.get("acc_name")) and ns["acc_name"] == nm and _is_float(ns.get("annl_rt")) and abs(ns.get("interest", -1) - ei) < 1e-6 and abs(ns.get("tot_blnc", -1) - eb) < 1e-6 and nm in out):
                return False, f"輸入 {inp} 時預期 acc_name={nm!r}, interest={ei}, tot_blnc={eb}"
        return True, "定存帳戶多型態讀取與利息計算正確！"

    def _chk_472_prac(g):
        c = _find_work_cell(ALL_TAGS[4], lambda x: _has_call(x["tree"], "float") and _has_binop(x["tree"], ast.Div))
        if c is None:
            return False, "請完成 4-7-2 練習題（百米短跑：兩行輸出姓名與平均秒速）"
        for inp, nm, spd in [(["陳小華", "100", "12.5"], "陳小華", 8.0), (["阿強", "150", "15.0"], "阿強", 10.0)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            lines = _nonempty_lines(out)
            if not (len(pr) == 3 and len(lines) == 2 and lines[0] == nm and abs(float(lines[1]) - spd) < 1e-6):
                return False, f"輸入 {inp} 時預期兩行 {nm!r} 與 {spd}"
        return True, "百米短跑姓名與平均秒速計算正確！"

    def _chk_472_chal(g):
        c = _find_work_cell(ALL_TAGS[5], lambda x: _has_call(x["tree"], "float") and _has_binop(x["tree"], ast.Mult))
        if c is None:
            return False, "請完成 4-7-2 挑戰題（咖啡點餐：三行輸出品名、原價、實付金額）"
        for inp, nm, orig, pay in [(["拿鐵咖啡", "3", "0.85"], "拿鐵咖啡", 240, 204.0), (["美式咖啡", "5", "0.9"], "美式咖啡", 400, 360.0)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            lines = _nonempty_lines(out)
            if not (len(pr) == 3 and len(lines) == 3 and lines[0] == nm and int(float(lines[1])) == orig and abs(float(lines[2]) - pay) < 1e-6):
                return False, f"輸入 {inp} 時預期三行 {nm!r} / {orig} / {pay}"
        return True, "星光咖啡館外帶點餐結帳單完成！"

    # --- 4-7-3 ---
    def _chk_473_demo(g):
        c = _find_demo_cell(lambda x: {"demo_bs_fr", "demo_km", "demo_passengers"} <= x["top_names"])
        if c is None:
            return False, "請執行 4-7-3 範例儲存格（含計程車包車費用試算）"
        ok, ns, out, _, _, err = _run_io_sandbox(c["tree"], ["100", "10 4"])
        if not ok:
            return False, f"範例執行失敗：{err}"
        if not (ns.get("demo_totfr") == 360 and ns.get("demo_pfr") == 90):
            return False, "範例執行結果不符合預期"
        return True, "4-7-3 範例執行成功！"

    def _chk_473_fill(g):
        c = _find_work_cell(ALL_TAGS[6], lambda x: {"coupon", "item1", "item2", "subtotal", "tot_pay"} <= x["top_names"])
        if c is None:
            return False, "請完成 4-7-3 填空題（第一行 coupon、第二行 map(int, input().split())）"
        for inp, sub, pay in [(["100", "250 180"], 430, 330), (["50", "120 90"], 210, 160)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            if not (len(pr) == 2 and _is_int(ns.get("subtotal")) and ns["subtotal"] == sub and _is_int(ns.get("tot_pay")) and ns["tot_pay"] == pay and str(sub) in out and str(pay) in out):
                return False, f"輸入 {inp} 時預期 subtotal={sub}, tot_pay={pay}"
        return True, "滿額購物金與商品單價混合行讀取正確！"

    def _chk_473_prac(g):
        c = _find_work_cell(ALL_TAGS[7], lambda x: _has_call(x["tree"], "split") and _has_binop(x["tree"], ast.FloorDiv))
        if c is None:
            return False, "請完成 4-7-3 練習題（兩行輸出「總分 平均分」與「差值」，平均需用 // 整除）"
        for inp, l0, l1 in [(["60", "80 90"], ["170", "85"], "25"), (["70", "65 65"], ["130", "65"], "-5"), (["75", "80 81"], ["161", "80"], "5")]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            lines = _nonempty_lines(out)
            if not (len(pr) == 2 and len(lines) == 2 and lines[0].split() == l0 and lines[1] == l1):
                return False, f"輸入 {inp} 時預期兩行 {' '.join(l0)!r} 與 {l1!r}，實際為 {lines!r}"
        return True, "及格基準分與兩科成績差值計算正確！"

    def _chk_473_chal(g):
        c = _find_work_cell(ALL_TAGS[8], lambda x: _has_call(x["tree"], "split") and _has_call(x["tree"], "abs"))
        if c is None:
            return False, "請完成 4-7-3 挑戰題（遊樂園雙人套票：兩行輸出「A花費 B花費」與「差額」）"
        for inp, l0, l1 in [(["200", "5 8"], ["250", "280"], "30"), (["150", "12 4"], ["270", "190"], "80")]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            lines = _nonempty_lines(out)
            if not (len(pr) == 2 and len(lines) == 2 and lines[0].split() == l0 and lines[1] == l1):
                return False, f"輸入 {inp} 時預期兩行 {' '.join(l0)!r} 與 {l1!r}，實際為 {lines!r}"
        return True, "遊樂園基礎門票與雙人代幣花費計算完成！"

    # --- 4-7-4 ---
    def _chk_474_demo(g):
        c = _find_demo_cell(lambda x: {"demo_x1", "demo_y1", "demo_x2", "demo_y2", "demo_mdst"} <= x["top_names"])
        if c is None:
            return False, "請執行 4-7-4 範例儲存格（含無人機巡邏航線）"
        ok, ns, out, _, _, err = _run_io_sandbox(c["tree"], ["1 2", "4 6"])
        if not ok:
            return False, f"範例執行失敗：{err}"
        if not (ns.get("demo_mdst") == 7 and ns.get("demo_edsq") == 25 and abs(ns.get("demo_mid_x", 0) - 2.5) < 1e-6 and abs(ns.get("demo_mid_y", 0) - 4.0) < 1e-6):
            return False, "範例執行結果不符合預期"
        return True, "4-7-4 範例執行成功！"

    def _chk_474_fill(g):
        c = _find_work_cell(ALL_TAGS[9], lambda x: {"x1", "y1", "x2", "y2", "w047", "h047", "perimeter", "ar047"} <= x["top_names"])
        if c is None:
            return False, "請完成 4-7-4 填空題（補齊第 2 行座標、h047 與 ar047）"
        for inp, ew, eh, ep, ea in [(["1 2", "5 7"], 4, 5, 18, 20), (["6 9", "2 3"], 4, 6, 20, 24)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            if not (len(pr) == 2 and ns.get("w047") == ew and ns.get("h047") == eh and ns.get("perimeter") == ep and ns.get("ar047") == ea):
                return False, f"輸入 {inp} 時預期 w={ew}, h={eh}, perimeter={ep}, ar047={ea}"
        return True, "對角兩點外接矩形尺寸與面積計算正確！"

    def _chk_474_prac(g):
        c = _find_work_cell(ALL_TAGS[10], lambda x: _has_call(x["tree"], "split") and _has_call(x["tree"], "abs"))
        if c is None:
            return False, "請完成 4-7-4 練習題（無人機兩行座標：第一行曼哈頓距離、第二行歐式距離）"
        for inp, md, ed in [(["0 0", "3 4"], "7", 5.0), (["5 12", "0 0"], "17", 13.0)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            lines = _nonempty_lines(out)
            if not (len(pr) == 2 and len(lines) == 2 and lines[0] == md and abs(float(lines[1]) - ed) < 1e-6):
                return False, f"輸入 {inp} 時預期兩行 {md!r} 與 {ed}"
        return True, "無人機曼哈頓與歐式距離計算完全正確！"

    def _chk_474_chal(g):
        c = _find_work_cell(ALL_TAGS[11], lambda x: _has_call(x["tree"], "split") and _has_call(x["tree"], "max") and _has_call(x["tree"], "abs"))
        if c is None:
            return False, "請完成 4-7-4 挑戰題（最小外接正方形：兩行輸出邊長與面積）"
        for inp, l0, l1 in [(["1 2", "4 8"], "6", "36"), (["10 3", "2 5"], "8", "64")]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            lines = _nonempty_lines(out)
            if not (len(pr) == 2 and len(lines) == 2 and lines[0] == l0 and lines[1] == l1):
                return False, f"輸入 {inp} 時預期兩行 {l0!r} 與 {l1!r}，實際為 {lines!r}"
        return True, "兩頂點最小外接正方形邊長與面積計算完成！"

    # --- 4-7-5（嚴格純淨輸入：all prompt == ""）---
    def _chk_475_demo(g):
        c = _find_demo_cell(lambda x: {"demo_set1_a", "demo_t047", "demo_hoset"} <= x["top_names"])
        if c is None:
            return False, "請執行 4-7-5 範例儲存格（含羽球三局賽事統計）"
        ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], ["21 18", "15 21", "21 19"])
        if not ok:
            return False, f"範例執行失敗：{err}"
        if not (_has_pure_inputs(pr, 3) and ns.get("demo_t047") == 57 and ns.get("demo_tot_b") == 58 and ns.get("demo_scdff") == 1 and ns.get("demo_hoset") == 21):
            return False, "範例須為純淨讀入且計算結果正確"
        return True, "4-7-5 範例執行成功！"

    def _chk_475_fill(g):
        c = _find_work_cell(ALL_TAGS[12], lambda x: {"r1", "b1", "r2", "b2", "total_r", "total_b", "diff"} <= x["top_names"])
        if c is None:
            return False, "請完成 4-7-5 填空題（純淨讀入兩行得分並計算 abs(total_r - total_b)）"
        for inp, er, eb, ed in [(["10 15", "20 12"], 30, 27, 3), (["5 20", "8 15"], 13, 35, 22)]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            if not _has_pure_inputs(pr, 2):
                return False, "APCS 純淨題禁止在 input() 括號內填寫任何提示文字！"
            if not (ns.get("total_r") == er and ns.get("total_b") == eb and _is_int(ns.get("diff")) and ns["diff"] == ed):
                return False, f"輸入 {inp} 時預期 total_r={er}, total_b={eb}, diff={ed}"
        return True, "紅藍兩隊兩行得分純淨讀取正確！"

    def _chk_475_prac(g):
        c = _find_work_cell(ALL_TAGS[13], lambda x: _has_call(x["tree"], "split"))
        if c is None:
            return False, "請完成 4-7-5 練習題（純淨讀入兩行，輸出 remaining_hp 與 remaining_mp）"
        for inp, exp_lines in [(["100 50", "35 20"], ["65", "30"]), (["500 200", "120 180"], ["380", "20"])]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            if not _has_pure_inputs(pr, 2):
                return False, "APCS 純淨題禁止在 input() 括號內填寫任何提示文字！"
            if _nonempty_lines(out) != exp_lines:
                return False, f"輸入 {inp} 時預期兩行 {exp_lines!r}，實際為 {_nonempty_lines(out)!r}"
        return True, "冒險者戰鬥結算純淨輸出完全正確！"

    def _chk_475_chal(g):
        c = _find_work_cell(ALL_TAGS[14], lambda x: _has_call(x["tree"], "split"))
        if c is None:
            return False, "請完成 4-7-5 挑戰題（純淨讀入三行，第一行輸出兩人實付金額，第二行輸出總營業額）"
        for inp, l0, l1 in [(["15", "10 20", "8 10"], ["130", "110"], "240"), (["25", "4 15", "6 0"], ["85", "150"], "235")]:
            ok, ns, out, pr, _, err = _run_io_sandbox(c["tree"], inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            if not _has_pure_inputs(pr, 3):
                return False, "APCS 純淨題禁止在 input() 括號內填寫任何提示文字！"
            lines = _nonempty_lines(out)
            if not (len(lines) == 2 and lines[0].split() == l0 and lines[1] == l1):
                return False, f"輸入 {inp} 時預期兩行 {' '.join(l0)!r} 與 {l1!r}，實際為 {lines!r}"
        return True, "文具批發採購三行結算純淨輸出完成！"

    test_cases = [
        ("4-7-1", "範例題", "範例：連續三行純整數氣溫統計", 5, ("demo_tmrnn", "demo_tmpnn", "demo_tevnn"), _chk_471_demo),
        ("4-7-1", "填空題", "紙箱長寬高三行讀入與表面積", 5, ("box_len", "w", "height", "srfc_ar"), _chk_471_fill),
        ("4-7-1", "練習題", "射箭選拔賽三輪得分與穩定度", 5, ("score1", "score2", "score3"), _chk_471_prac),
        ("4-7-1", "挑戰題", "健走四天步數與極端差距統計", 5, ("day1", "day2", "day3", "day4"), _chk_471_chal),

        ("4-7-2", "範例題", "範例：文字整數浮點數三行混合讀入", 5, ("demo_pn047", "demo_plvl", "demo_cmltp"), _chk_472_demo),
        ("4-7-2", "填空題", "定存帳戶多型態讀取與利息", 5, ("acc_name", "annl_rt", "interest"), _chk_472_fill),
        ("4-7-2", "練習題", "百米短跑姓名與平均秒速", 5, ("runner_name", "speed_mps"), _chk_472_prac),
        ("4-7-2", "挑戰題", "咖啡館外帶點餐與折扣結帳", 5, ("drink_name", "cups", "discount"), _chk_472_chal),

        ("4-7-3", "範例題", "範例：單值行與多值行交替讀取", 5, ("demo_bs_fr", "demo_km", "demo_passengers"), _chk_473_demo),
        ("4-7-3", "填空題", "滿額購物金與商品單價混合讀取", 5, ("coupon", "item1", "item2"), _chk_473_fill),
        ("4-7-3", "練習題", "及格基準分與兩科成績差值", 5, ("passing_score", "s1", "s2"), _chk_473_prac),
        ("4-7-3", "挑戰題", "遊樂園門票與雙人代幣花費", 5, ("ticket_price", "tokens_a", "tokens_b"), _chk_473_chal),

        ("4-7-4", "範例題", "範例：兩行座標與曼哈頓距離", 5, ("demo_mdst", "demo_edsq"), _chk_474_demo),
        ("4-7-4", "填空題", "對角兩點外接矩形尺寸與面積", 5, ("w047", "h047", "ar047"), _chk_474_fill),
        ("4-7-4", "練習題", "無人機曼哈頓與歐式距離", 5, ("ax", "bx"), _chk_474_prac),
        ("4-7-4", "挑戰題", "兩頂點最小外接正方形邊長與面積", 5, ("p1x", "p2x"), _chk_474_chal),

        ("4-7-5", "範例題", "範例：APCS 純淨三行對戰得分統計", 5, ("demo_t047", "demo_scdff"), _chk_475_demo),
        ("4-7-5", "填空題", "紅藍兩隊兩行得分純淨讀取", 5, ("r1", "total_r", "diff"), _chk_475_fill),
        ("4-7-5", "練習題", "APCS 模擬實作：冒險者戰鬥結算", 5, ("hp", "damage"), _chk_475_prac),
        ("4-7-5", "挑戰題", "APCS 模擬實作：文具批發三行結算", 5, ("unit_price", "q_a"), _chk_475_chal),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通多行固定筆數與混合型別輸入，考場解析零失誤！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，多行輸入格式與資料型別處理清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 4-7：多行固定筆數讀取 —— 自動評分報告")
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
        "unit": "4-7",
        "unit_title": "多行固定筆數讀取",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_4_7.py",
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
auto_grade_unit_4_7()

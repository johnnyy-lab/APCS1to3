# ==============================================================================
# 🧪 《PythAPCS123》單元 5-2：邏輯運算子（and, or, not） —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_5_2.py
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
NOTEBOOK_FILE = "PythAPCS123_5-2_logical_operators_and_or_not.ipynb"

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



def auto_grade_unit_5_2(env=None):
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

    def _assign_node_of(tree, target_name):
        for stmt in reversed(tree.body):
            if isinstance(stmt, ast.Assign):
                for t in stmt.targets:
                    if isinstance(t, ast.Name) and t.id == target_name:
                        return stmt.value
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.target.id == target_name:
                return stmt.value
        return None

    def _has_ast_type(node, types):
        if node is None:
            return False
        return any(isinstance(n, types) for n in ast.walk(node))

    def _rewrite_overrides(tree, overrides):
        mod = copy.deepcopy(tree)
        replaced = set()
        new_body = []
        for stmt in mod.body:
            if isinstance(stmt, ast.Assert):
                continue
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                tgt = stmt.targets[0]
                if isinstance(tgt, ast.Name) and tgt.id in overrides and tgt.id not in replaced:
                    nm = tgt.id
                    replaced.add(nm)
                    ns = ast.Assign(
                        targets=[ast.Name(id=nm, ctx=ast.Store())],
                        value=ast.parse(repr(overrides[nm]), mode="eval").body,
                    )
                    ast.copy_location(ns, stmt)
                    new_body.append(ns)
                    continue
                if (
                    isinstance(tgt, (ast.Tuple, ast.List))
                    and isinstance(stmt.value, (ast.Tuple, ast.List))
                    and len(tgt.elts) == len(stmt.value.elts)
                ):
                    new_elts = list(stmt.value.elts)
                    changed = False
                    for idx, elt in enumerate(tgt.elts):
                        if isinstance(elt, ast.Name) and elt.id in overrides and elt.id not in replaced:
                            replaced.add(elt.id)
                            new_elts[idx] = ast.parse(repr(overrides[elt.id]), mode="eval").body
                            changed = True
                    if changed:
                        new_val = (
                            ast.Tuple(elts=new_elts, ctx=ast.Load())
                            if isinstance(stmt.value, ast.Tuple)
                            else ast.List(elts=new_elts, ctx=ast.Load())
                        )
                        ns = ast.Assign(targets=[tgt], value=new_val)
                        ast.copy_location(ns, stmt)
                        new_body.append(ns)
                        continue
            if (
                isinstance(stmt, ast.AnnAssign)
                and isinstance(stmt.target, ast.Name)
                and stmt.target.id in overrides
                and stmt.target.id not in replaced
            ):
                nm = stmt.target.id
                replaced.add(nm)
                ns = ast.Assign(
                    targets=[ast.Name(id=nm, ctx=ast.Store())],
                    value=ast.parse(repr(overrides[nm]), mode="eval").body,
                )
                ast.copy_location(ns, stmt)
                new_body.append(ns)
                continue
            new_body.append(stmt)
        mod.body = new_body
        ast.fix_missing_locations(mod)
        return mod, replaced

    def _run_override_sandbox(tree, overrides=None, step_limit=50000):
        if overrides:
            mod, replaced = _rewrite_overrides(tree, overrides)
            if replaced != set(overrides):
                return False, {}, "", "缺少題目初始變數宣告，請保留原本的初始變數"
        else:
            mod = copy.deepcopy(tree)
        buf = io.StringIO()
        steps = [0]

        def _tracer(frame, event, arg):
            if event == "line":
                steps[0] += 1
                if steps[0] > step_limit:
                    raise RuntimeError("程式執行步數超過上限（可能陷入無窮迴圈）")
            return _tracer

        old_stdout = sys.stdout
        old_trace = sys.gettrace()
        ns = {"__name__": "__main__"}
        sys.stdout = buf
        try:
            code_obj = compile(mod, "<student>", "exec")
            sys.settrace(_tracer)
            exec(code_obj, ns)
            return True, ns, buf.getvalue(), ""
        except RecursionError:
            return False, {}, buf.getvalue(), "超出遞迴深度上限"
        except Exception as exc:
            return False, {}, buf.getvalue(), f"{type(exc).__name__}: {exc}"
        finally:
            sys.settrace(old_trace)
            sys.stdout = old_stdout

    def _run_io_sandbox(tree, stdin_lines, step_limit=50000):
        lines_list = list(stdin_lines)
        it = iter(lines_list)
        buf = io.StringIO()

        def _fake_input(prompt=""):
            try:
                return next(it)
            except StopIteration:
                raise EOFError("輸入行數不足")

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
        ns = {"__name__": "__main__", "input": _fake_input}
        sys.stdout = buf
        sys.stdin = io.StringIO("\n".join(lines_list) + "\n")
        try:
            code_obj = compile(copy.deepcopy(tree), "<student>", "exec")
            sys.settrace(_tracer)
            exec(code_obj, ns)
            return True, ns, buf.getvalue(), ""
        except RecursionError:
            return False, {}, buf.getvalue(), "超出遞迴深度上限"
        except Exception as exc:
            return False, {}, buf.getvalue(), f"{type(exc).__name__}: {exc}"
        finally:
            sys.settrace(old_trace)
            sys.stdout = old_stdout
            sys.stdin = old_stdin

    def _nonempty_lines(out):
        return [ln.strip() for ln in out.splitlines() if ln.strip()]

    def _check_io_cases(tree, cases, label=""):
        for inp, exp_lines in cases:
            ok, _ns, out, err = _run_io_sandbox(tree, inp)
            if not ok:
                return False, f"執行錯誤：{err}"
            got = _nonempty_lines(out)
            if got != exp_lines:
                return False, f"{label}輸入 {inp} 時預期輸出 {exp_lines!r}，實際為 {got!r}"
        return True, "全部測資通過！"

    ALL_TAGS = [
        "實驗室安全門禁系統規定",
        "遊戲角色雙重屬性覺醒判定",
        "二維平面第一象限內部點檢驗",
        "氣象局颱風天警戒通報標準",
        "棋盤遊戲出界警報檢測",
        "幸運摸彩中獎資格判定",
        "數位防盜電子鎖警報偵測",
        "排除星期天維修日預約系統",
        "非零數值防呆檢驗",
        "電商平台黑卡 VIP 免運費促銷資格判定",
        "兼職錄取資格複合檢驗",
        "閏年判斷的經典純邏輯一行式",
        "雙感應器防盜走廊",
        "奇偶互斥判定",
        "APCS c461 前哨戰",
    ]

    def _chk_demo(vars_req, label):
        c = _find_demo_cell(lambda x: set(vars_req) <= x["top_names"])
        if c is None:
            return False, f"請執行 {label} 範例儲存格"
        ok, _ns, _o, err = _run_override_sandbox(c["tree"])
        if not ok:
            return False, f"範例執行錯誤：{err}"
        return True, f"{label} 範例執行成功！"

    def _chk_521_fill(g):
        c = _find_work_cell(ALL_TAGS[0], lambda x: {"temp052", "bdg_lvl", "sf_entr"} <= x["top_names"])
        if c is None:
            return False, "請完成 5-2-1 填空題（填入 <、and、>=）"
        for ov, exp in [(None, True), ({"temp052": 36.6, "bdg_lvl": 3}, True), ({"temp052": 37.5, "bdg_lvl": 3}, False), ({"temp052": 36.6, "bdg_lvl": 2}, True), ({"temp052": 36.6, "bdg_lvl": 1}, False)]:
            ok, ns, _o, err = _run_override_sandbox(c["tree"], ov)
            if not ok or ns.get("sf_entr") is not exp:
                return False, f"當 {ov or '預設值'} 時預期 sf_entr={exp}"
        return True, "實驗室雙重門禁檢驗正確！"

    def _chk_521_prac(g):
        c = _find_work_cell(ALL_TAGS[1], lambda x: _has_call(x["tree"], "split") and "50" in x["unparsed"] and "200" in x["unparsed"])
        if c is None:
            return False, "請完成 5-2-1 練習題（level >= 50 and mana >= 200）"
        return _check_io_cases(c["tree"], [(["55 240"], ["True"]), (["50 200"], ["True"]), (["52 180"], ["False"]), (["49 250"], ["False"]), (["100 1000"], ["True"]), (["9 900"], ["False"])])

    def _chk_521_chal(g):
        c = _find_work_cell(ALL_TAGS[2], lambda x: _has_call(x["tree"], "split") and "and" in x["unparsed"])
        if c is None:
            return False, "請完成 5-2-1 挑戰題（第一象限內部點 pt_x > 0 and pt_y > 0）"
        return _check_io_cases(c["tree"], [(["3 4"], ["True"]), (["0 5"], ["False"]), (["5 0"], ["False"]), (["-1 3"], ["False"])])

    def _chk_522_fill(g):
        c = _find_work_cell(ALL_TAGS[3], lambda x: {"wind_scale", "rainfall", "alrt_trgg"} <= x["top_names"])
        if c is None:
            return False, "請完成 5-2-2 填空題（填入 >=、or、>=）"
        for ov, exp in [(None, True), ({"wind_scale": 8, "rainfall": 420}, True), ({"wind_scale": 10, "rainfall": 100}, True), ({"wind_scale": 9, "rainfall": 350}, True), ({"wind_scale": 9, "rainfall": 349}, False)]:
            ok, ns, _o, err = _run_override_sandbox(c["tree"], ov)
            if not ok or ns.get("alrt_trgg") is not exp:
                return False, f"當 {ov or '預設值'} 時預期 alrt_trgg={exp}"
        return True, "防颱警戒聯集判定正確！"

    def _chk_522_prac(g):
        c = _find_work_cell(ALL_TAGS[4], lambda x: _has_call(x["tree"], "input") and "8" in x["unparsed"] and "or" in x["unparsed"])
        if c is None:
            return False, "請完成 5-2-2 練習題（col < 0 or col >= 8）"
        return _check_io_cases(c["tree"], [(["-1"], ["True"]), (["0"], ["False"]), (["7"], ["False"]), (["8"], ["True"]), (["10"], ["True"])])

    def _chk_522_chal(g):
        c = _find_work_cell(ALL_TAGS[5], lambda x: _has_call(x["tree"], "input") and "77" in x["unparsed"] and "11" in x["unparsed"])
        if c is None:
            return False, "請完成 5-2-2 挑戰題（number == 77 or number % 11 == 0）"
        return _check_io_cases(c["tree"], [(["77"], ["True"]), (["22"], ["True"]), (["0"], ["True"]), (["78"], ["False"])])

    def _chk_523_fill(g):
        c = _find_work_cell(ALL_TAGS[6], lambda x: {"admn_athr", "shld_alrm"} <= x["top_names"])
        if c is None:
            return False, "請完成 5-2-3 填空題（填入 not）"
        for ov, exp in [(None, True), ({"admn_athr": False}, True), ({"admn_athr": True}, False)]:
            ok, ns, _o, err = _run_override_sandbox(c["tree"], ov)
            if not ok or ns.get("shld_alrm") is not exp:
                return False, f"當 {ov or '預設值'} 時預期 shld_alrm={exp}"
        return True, "電子鎖否定反相正確！"

    def _chk_523_prac(g):
        c = _find_work_cell(ALL_TAGS[7], lambda x: _has_call(x["tree"], "input") and "7" in x["unparsed"])
        if c is None:
            return False, "請完成 5-2-3 練習題（not (day == 7) 或 day != 7）"
        return _check_io_cases(c["tree"], [(["3"], ["True"]), (["7"], ["False"]), (["1"], ["True"])])

    def _chk_523_chal(g):
        c = _find_work_cell(ALL_TAGS[8], lambda x: _has_call(x["tree"], "input") and "0" in x["unparsed"])
        if c is None:
            return False, "請完成 5-2-3 挑戰題（not (denominator == 0) 或 != 0）"
        return _check_io_cases(c["tree"], [(["5"], ["True"]), (["-3"], ["True"]), (["0"], ["False"])])

    def _chk_524_fill(g):
        c = _find_work_cell(ALL_TAGS[9], lambda x: {"cart", "is_member", "has_fr_pss", "fr_shpp"} <= x["top_names"])
        if c is None:
            return False, "請完成 5-2-4 填空題（填入 and 與 or）"
        for ov, exp in [
            (None, True),
            ({"cart": 1200, "is_member": True, "has_fr_pss": False}, True),
            ({"cart": 1000, "is_member": True, "has_fr_pss": False}, True),
            ({"cart": 999, "is_member": True, "has_fr_pss": False}, False),
            ({"cart": 500, "is_member": False, "has_fr_pss": True}, True),
            ({"cart": 1200, "is_member": False, "has_fr_pss": False}, False),
        ]:
            ok, ns, _o, err = _run_override_sandbox(c["tree"], ov)
            if not ok or ns.get("fr_shpp") is not exp:
                return False, f"當 {ov or '預設值'} 時預期 fr_shpp={exp}"
        return True, "複合免運資格判定正確！"

    def _chk_524_prac(g):
        c = _find_work_cell(ALL_TAGS[10], lambda x: _has_call(x["tree"], "split") and "18" in x["unparsed"])
        if c is None:
            return False, "請完成 5-2-4 練習題（兩行讀入，判斷錄取複合資格）"
        return _check_io_cases(c["tree"], [
            (["20 1", "0"], ["True"]),
            (["18 1", "0"], ["True"]),
            (["17 1", "0"], ["False"]),
            (["16 0", "0"], ["False"]),
            (["16 0", "1"], ["True"]),
            (["20 0", "0"], ["False"]),
        ])

    def _chk_524_chal(g):
        c = _find_work_cell(ALL_TAGS[11], lambda x: _has_call(x["tree"], "input") and "400" in x["unparsed"])
        if c is None:
            return False, "請完成 5-2-4 挑戰題（閏年判斷邏輯）"
        return _check_io_cases(c["tree"], [(["2000"], ["True"]), (["1900"], ["False"]), (["2024"], ["True"]), (["2023"], ["False"])])

    def _chk_525_fill(g):
        c = _find_work_cell(ALL_TAGS[12], lambda x: {"sensor_a", "sensor_b", "xor_actv"} <= x["top_names"])
        if c is None:
            return False, "請完成 5-2-5 填空題（填入 not、or、not 完成 XOR）"
        for ov, exp in [
            (None, True),
            ({"sensor_a": True, "sensor_b": False}, True),
            ({"sensor_a": False, "sensor_b": True}, True),
            ({"sensor_a": True, "sensor_b": True}, False),
            ({"sensor_a": False, "sensor_b": False}, False),
        ]:
            ok, ns, _o, err = _run_override_sandbox(c["tree"], ov)
            if not ok or ns.get("xor_actv") is not exp:
                return False, f"當 {ov or '預設值'} 時預期 xor_actv={exp}"
        return True, "雙感應器 XOR 互斥判定正確！"

    def _chk_525_prac(g):
        c = _find_work_cell(ALL_TAGS[13], lambda x: _has_call(x["tree"], "split") and "%" in x["unparsed"])
        if c is None:
            return False, "請完成 5-2-5 練習題（恰好一奇一偶 XOR 判定）"
        return _check_io_cases(c["tree"], [(["3 8"], ["True"]), (["4 7"], ["True"]), (["4 8"], ["False"]), (["3 5"], ["False"])])

    def _chk_525_chal(g):
        c = _find_work_cell(ALL_TAGS[14], lambda x: _has_call(x["tree"], "split") and _has_call(x["tree"], "bool"))
        if c is None:
            return False, "請完成 5-2-5 挑戰題（bool 轉型後進行 XOR 判定）"
        return _check_io_cases(c["tree"], [(["5 0"], ["True"]), (["0 -3"], ["True"]), (["2 9"], ["False"]), (["0 0"], ["False"])])

    test_cases = [
        ("5-2-1", "範例題", "範例：and 邏輯運算子真值表", 5, ("demo_rslt", "demo_schok"), lambda g: _chk_demo(("demo_rslt", "demo_schok"), "5-2-1")),
        ("5-2-1", "填空題", "實驗室安全門禁雙重檢驗", 5, ("sf_entr",), _chk_521_fill),
        ("5-2-1", "練習題", "遊戲角色等級與能量雙重覺醒", 5, ("level", "mana"), _chk_521_prac),
        ("5-2-1", "挑戰題", "二維平面第一象限內部點檢驗", 5, ("pt_x", "pt_y"), _chk_521_chal),

        ("5-2-2", "範例題", "範例：or 邏輯運算子真值表", 5, ("demo_r052", "demo_cgd"), lambda g: _chk_demo(("demo_r052", "demo_cgd"), "5-2-2")),
        ("5-2-2", "填空題", "氣象防颱警戒通報標準", 5, ("alrt_trgg",), _chk_522_fill),
        ("5-2-2", "練習題", "棋盤出界警報檢測", 5, ("col",), _chk_522_prac),
        ("5-2-2", "挑戰題", "幸運摸彩中獎資格判定", 5, ("number",), _chk_522_chal),

        ("5-2-3", "範例題", "範例：not 邏輯否定運算子", 5, ("demo_opn", "demo_wday"), lambda g: _chk_demo(("demo_opn", "demo_wday"), "5-2-3")),
        ("5-2-3", "填空題", "防盜電子鎖警報開關", 5, ("shld_alrm",), _chk_523_fill),
        ("5-2-3", "練習題", "排除星期天維修日預約檢驗", 5, ("day",), _chk_523_prac),
        ("5-2-3", "挑戰題", "分母非零防呆檢驗", 5, ("denominator",), _chk_523_chal),

        ("5-2-4", "範例題", "範例：邏輯運算優先級", 5, ("demo_eat", "demo_ea052"), lambda g: _chk_demo(("demo_eat", "demo_ea052"), "5-2-4")),
        ("5-2-4", "填空題", "電商 VIP 免運資格判定", 5, ("fr_shpp",), _chk_524_fill),
        ("5-2-4", "練習題", "兼職錄取資格複合檢驗", 5, ("age", "has_coding"), _chk_524_prac),
        ("5-2-4", "挑戰題", "閏年判斷純邏輯一行式", 5, ("year",), _chk_524_chal),

        ("5-2-5", "範例題", "範例：互斥或 XOR 純邏輯實作", 5, ("demo_xfrml", "demo_svld"), lambda g: _chk_demo(("demo_xfrml", "demo_svld"), "5-2-5")),
        ("5-2-5", "填空題", "雙感應器 XOR 互斥檢驗", 5, ("xor_actv",), _chk_525_fill),
        ("5-2-5", "練習題", "數值奇偶互斥判定", 5, ("num1", "num2"), _chk_525_prac),
        ("5-2-5", "挑戰題", "APCS c461 前哨戰 XOR", 5, ("in1", "in2"), _chk_525_chal),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 and／or／not 邏輯運算與優先級，考場零 WA！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，布林邏輯觀念清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 5-2：邏輯運算子（and, or, not） —— 自動評分報告")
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
        "unit": "5-2",
        "unit_title": "邏輯運算子（and, or, not）",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_5_2.py",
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
auto_grade_unit_5_2()

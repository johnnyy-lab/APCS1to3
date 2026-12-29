# ==============================================================================
# 🧪 《PythAPCS123》單元 5-7：旗標變數、單一出口與無解防禦 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_5_7.py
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
NOTEBOOK_FILE = "PythAPCS123_5-7_flag_variables_and_state_control.ipynb"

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



def auto_grade_unit_5_7(env=None):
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

    def _count_call(tree, name):
        cnt = 0
        for n in ast.walk(tree):
            if isinstance(n, ast.Call):
                if isinstance(n.func, ast.Name) and n.func.id == name:
                    cnt += 1
                elif isinstance(n.func, ast.Attribute) and n.func.attr == name:
                    cnt += 1
        return cnt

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

    def _is_static_false(node):
        return isinstance(node, ast.Constant) and not bool(node.value)

    def _is_static_true(node):
        return isinstance(node, ast.Constant) and bool(node.value)

    def _prune_dead_stmts(stmts):
        out = []
        for s in stmts:
            if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(s, ast.If):
                if _is_static_false(s.test):
                    out.extend(_prune_dead_stmts(s.orelse))
                    continue
                if _is_static_true(s.test):
                    out.extend(_prune_dead_stmts(s.body))
                    continue
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                ns.orelse = _prune_dead_stmts(s.orelse)
                out.append(ns)
                continue
            if isinstance(s, ast.While):
                if _is_static_false(s.test):
                    out.extend(_prune_dead_stmts(s.orelse))
                    continue
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                ns.orelse = _prune_dead_stmts(s.orelse)
                out.append(ns)
                continue
            if isinstance(s, (ast.For, ast.AsyncFor)):
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                ns.orelse = _prune_dead_stmts(s.orelse)
                out.append(ns)
                continue
            if isinstance(s, (ast.With, ast.AsyncWith)):
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                out.append(ns)
                continue
            if isinstance(s, ast.Try):
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                ns.orelse = _prune_dead_stmts(s.orelse)
                ns.finalbody = _prune_dead_stmts(s.finalbody)
                ns.handlers = []
                for h in s.handlers:
                    nh = copy.copy(h)
                    nh.body = _prune_dead_stmts(h.body)
                    ns.handlers.append(nh)
                out.append(ns)
                continue
            out.append(s)
        return out

    def _prune_dead_tree(tree):
        return ast.Module(body=_prune_dead_stmts(tree.body), type_ignores=[])

    def _check_single_exit_print(tree):
        if any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in ast.walk(tree)):
            return False, "請勿包裝額外函式輸出，請直接在程式末端使用單一 print()"
        if _has_call(tree, "write"):
            return False, "請勿使用 write() 繞過單一 print() 出口原則"
        call_funcs = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
        for n in ast.walk(tree):
            if isinstance(n, ast.Name) and n.id == "print" and id(n) not in call_funcs:
                return False, "請勿將 print 指派給別名變數"
        live = _prune_dead_tree(tree)
        if _count_call(live, "print") != 1:
            return False, f"請遵守單一出口原則，程式內 print() 次數應為 1（目前：{_count_call(live, 'print')} 次）"
        top_prints = [
            s for s in live.body
            if isinstance(s, ast.Expr)
            and isinstance(s.value, ast.Call)
            and isinstance(s.value.func, ast.Name)
            and s.value.func.id == "print"
        ]
        if len(top_prints) != 1:
            return False, "請將唯一的 print() 放在程式最外層（頂層）作為單一出口，勿放在條件分支內"
        return True, ""

    def _has_if_else(tree):
        return any(isinstance(n, ast.If) and len(n.orelse) > 0 for n in ast.walk(tree))

    def _has_elif(tree):
        return any(
            isinstance(n, ast.If) and len(n.orelse) == 1 and isinstance(n.orelse[0], ast.If)
            for n in ast.walk(tree)
        )

    def _has_nested_if(tree):
        for n in ast.walk(tree):
            if isinstance(n, ast.If):
                for stmt in n.body:
                    if any(isinstance(sub, ast.If) for sub in ast.walk(stmt)):
                        return True
        return False

    def _count_if(tree):
        return sum(1 for n in ast.walk(tree) if isinstance(n, ast.If))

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

    ALL_TAGS = (
        "# 違規記錄旗標（has_vltn）：",
        "# 特殊幸運號碼偵測旗標：",
        "# 負數警報旗標：",
        "# 質數候選除數檢驗旗標（has_factor）：",
        "# 門檻及格旗標鎖定：",
        "# 超標警報單向鎖定：",
        "# 單一出口門票定價：",
        "# 數值特性標籤單一輸出：",
        "# 購物折扣標籤單一出口：",
        "# 航空托運行李雙重合格會審：",
        "# 獎助學金雙指標審查：",
        "# 三合一健康指數檢驗：",
        "# 數值特性多重符合與無解防禦：",
        "# 幸運數字因數匹配與無解防禦：",
        "# 區間命中與無解防禦大挑戰：",
    )

    def _chk_571_demo():
        c = _find_demo_cell(lambda x: "demo_found" in x["top_names"] and "demo_tg" in x["top_names"])
        if c is None:
            return False, "請執行 5-7-1 範例格（含 demo_found 與 demo_tg）"
        ok, ns, _out, err = _run_override_sandbox(c["tree"])
        if not ok:
            return False, f"範例格執行錯誤：{err}"
        if ns.get("demo_found") is True:
            return True, "5-7-1 範例已執行通過！"
        return False, "範例執行結果不符預期"

    def _chk_571_fill():
        c = _find_work_cell(
            "# 違規記錄旗標（has_vltn）：",
            lambda x: "late" in x["top_names"] and "uniform" in x["top_names"] and "phone" in x["top_names"] and "has_vltn" in x["top_names"],
        )
        if c is None:
            return False, "尚未找到 5-7-1 填空題作答（請保留 late、uniform、phone、has_vltn）"
        ok, ns, _out, err = _run_override_sandbox(c["tree"])
        if not ok or ns.get("has_vltn") is not True:
            return False, f"原測資 (0,1,0) 時 has_vltn 應為 True（目前：{ns.get('has_vltn') if ok else err}）"
        for ov, exp in (
            ({"late": 0, "uniform": 0, "phone": 0}, False),
            ({"late": 1, "uniform": 0, "phone": 0}, True),
            ({"late": 0, "uniform": 0, "phone": 1}, True),
            ({"late": 1, "uniform": 1, "phone": 1}, True),
        ):
            ok, ns, _out, err = _run_override_sandbox(c["tree"], ov)
            if not ok or ns.get("has_vltn") is not exp:
                return False, f"覆寫 {ov} 時 has_vltn 應為 {exp}（目前：{ns.get('has_vltn') if ok else err}）"
        return True, "5-7-1 填空通過！"

    def _chk_571_prac():
        c = _find_work_cell(
            "# 特殊幸運號碼偵測旗標：",
            lambda x: _has_call(x["tree"], "input") and ("has_seven" in x["top_names"] or ("7" in x["unparsed"] and "has_negative" not in x["top_names"] and "has_top_score" not in x["top_names"])),
        )
        if c is None:
            return False, "尚未找到 5-7-1 練習題作答（特殊幸運號碼偵測旗標）"
        return _check_io_cases(c["tree"], [
            (["3 7 9"], ["True"]),
            (["7 1 2"], ["True"]),
            (["1 2 7"], ["True"]),
            (["1 2 3"], ["False"]),
            (["7 7 7"], ["True"]),
            (["17 27 37"], ["False"]),
        ])

    def _chk_571_chal():
        c = _find_work_cell(
            "# 負數警報旗標：",
            lambda x: _has_call(x["tree"], "input") and ("has_negative" in x["top_names"] or ("< 0" in x["unparsed"] and "7" not in x["unparsed"] and "90" not in x["unparsed"])),
        )
        if c is None:
            return False, "尚未找到 5-7-1 挑戰題作答（負數警報旗標）"
        return _check_io_cases(c["tree"], [
            (["-1 5 10"], ["True"]),
            (["5 -3 10"], ["True"]),
            (["5 10 -9"], ["True"]),
            (["0 5 10"], ["False"]),
            (["0 0 0"], ["False"]),
            (["-1 -2 -3"], ["True"]),
        ])

    def _chk_572_demo():
        c = _find_demo_cell(lambda x: "demo_tg057" in x["top_names"] and "demo_fnd" in x["top_names"])
        if c is None:
            return False, "請執行 5-7-2 範例格（含 demo_tg057 與 demo_fnd）"
        ok, ns, _out, err = _run_override_sandbox(c["tree"])
        if not ok:
            return False, f"範例格執行錯誤：{err}"
        if ns.get("demo_fnd") is True:
            return True, "5-7-2 範例已執行通過！"
        return False, "範例執行結果不符預期"

    def _chk_572_fill():
        c = _find_work_cell(
            "# 質數候選除數檢驗旗標（has_factor）：",
            lambda x: "candidate" in x["top_names"] and "has_factor" in x["top_names"],
        )
        if c is None:
            return False, "尚未找到 5-7-2 填空題作答（請保留 candidate、has_factor）"
        ok, ns, _out, err = _run_override_sandbox(c["tree"])
        if not ok or ns.get("has_factor") is not True:
            return False, f"原測資 candidate=15 時 has_factor 應為 True（目前：{ns.get('has_factor') if ok else err}）"
        for val, exp in ((4, True), (7, False), (6, True), (25, False)):
            ok, ns, _out, err = _run_override_sandbox(c["tree"], {"candidate": val})
            if not ok or ns.get("has_factor") is not exp:
                return False, f"覆寫 candidate={val} 時 has_factor 應為 {exp}（目前：{ns.get('has_factor') if ok else err}）"
        return True, "5-7-2 填空通過！"

    def _chk_572_prac():
        c = _find_work_cell(
            "# 門檻及格旗標鎖定：",
            lambda x: _has_call(x["tree"], "input") and ("has_top_score" in x["top_names"] or ("90" in x["unparsed"] and "ALARM" not in x["unparsed"])),
        )
        if c is None:
            return False, "尚未找到 5-7-2 練習題作答（門檻及格旗標鎖定）"
        return _check_io_cases(c["tree"], [
            (["92 75 80"], ["True"]),
            (["70 90 60"], ["True"]),
            (["60 70 95"], ["True"]),
            (["88 89 70"], ["False"]),
            (["89 89 89"], ["False"]),
        ])

    def _chk_572_chal():
        c = _find_work_cell(
            "# 超標警報單向鎖定：",
            lambda x: _has_call(x["tree"], "input") and "ALARM" in x["unparsed"] and "ALL NORMAL" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-7-2 挑戰題作答（超標警報單向鎖定）"
        return _check_io_cases(c["tree"], [
            (["85 40 50"], ["ALARM"]),
            (["40 80 50"], ["ALARM"]),
            (["40 50 90"], ["ALARM"]),
            (["79 79 79"], ["ALL NORMAL"]),
            (["80 80 80"], ["ALARM"]),
        ])

    def _chk_573_demo():
        c = _find_demo_cell(lambda x: "demo_sc057" in x["top_names"] and "demo_stts" in x["top_names"])
        if c is None:
            return False, "請執行 5-7-3 範例格（含 demo_sc057 與 demo_stts）"
        ok, ns, out, err = _run_override_sandbox(c["tree"])
        if not ok:
            return False, f"範例格執行錯誤：{err}"
        if ns.get("demo_stts") == "PASSED" and "PASSED" in out:
            return True, "5-7-3 範例已執行通過！"
        return False, "範例執行結果不符預期"

    def _chk_573_fill():
        c = _find_work_cell(
            "# 單一出口門票定價：",
            lambda x: "age057" in x["top_names"] and "is_student" in x["top_names"] and "prc057" in x["top_names"],
        )
        if c is None:
            return False, "尚未找到 5-7-3 填空題作答（請保留 age057、is_student、prc057）"
        ok_se, msg_se = _check_single_exit_print(c["tree"])
        if not ok_se:
            return False, msg_se
        ok, ns, out, err = _run_override_sandbox(c["tree"])
        if not ok or ns.get("prc057") != 150 or "150" not in out:
            return False, f"原測資 (20, True) 應得 prc057=150 且輸出含 150（目前：{ns.get('prc057') if ok else err}）"
        for ov, exp in (
            ({"age057": 5, "is_student": True}, 0),
            ({"age057": 20, "is_student": False}, 300),
            ({"age057": 6, "is_student": False}, 300),
        ):
            ok, ns, out, err = _run_override_sandbox(c["tree"], ov)
            if not ok or ns.get("prc057") != exp or str(exp) not in out:
                return False, f"覆寫 {ov} 應得 prc057={exp} 且輸出含 {exp}（目前：{ns.get('prc057') if ok else err}）"
        return True, "5-7-3 填空通過！"

    def _chk_573_prac():
        c = _find_work_cell(
            "# 數值特性標籤單一輸出：",
            lambda x: _has_call(x["tree"], "input") and "POSITIVE EVEN" in x["unparsed"] and "NEGATIVE" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-7-3 練習題作答（數值特性標籤單一輸出）"
        ok_se, msg_se = _check_single_exit_print(c["tree"])
        if not ok_se:
            return False, msg_se
        return _check_io_cases(c["tree"], [
            (["8"], ["POSITIVE EVEN"]),
            (["7"], ["POSITIVE ODD"]),
            (["-7"], ["NEGATIVE"]),
            (["-8"], ["NEGATIVE"]),
            (["0"], ["ZERO"]),
        ])

    def _chk_573_chal():
        c = _find_work_cell(
            "# 購物折扣標籤單一出口：",
            lambda x: _has_call(x["tree"], "input") and "GOLD" in x["unparsed"] and "SILVER" in x["unparsed"] and "NONE" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-7-3 挑戰題作答（購物折扣標籤單一出口）"
        ok_se, msg_se = _check_single_exit_print(c["tree"])
        if not ok_se:
            return False, msg_se
        return _check_io_cases(c["tree"], [
            (["3000"], ["GOLD"]),
            (["2999"], ["SILVER"]),
            (["1000"], ["SILVER"]),
            (["999"], ["NONE"]),
            (["0"], ["NONE"]),
            (["5000"], ["GOLD"]),
        ])

    def _chk_574_demo():
        c = _find_demo_cell(lambda x: "demo_lenok" in x["top_names"] and "demo_digok" in x["top_names"])
        if c is None:
            return False, "請執行 5-7-4 範例格（含 demo_lenok 與 demo_digok）"
        ok, ns, out, err = _run_override_sandbox(c["tree"])
        if not ok:
            return False, f"範例格執行錯誤：{err}"
        if ns.get("demo_lenok") is True and ns.get("demo_digok") is True and "STRONG" in out:
            return True, "5-7-4 範例已執行通過！"
        return False, "範例執行結果不符預期"

    def _chk_574_fill():
        c = _find_work_cell(
            "# 航空托運行李雙重合格會審：",
            lambda x: "weight" in x["top_names"] and "dimension" in x["top_names"] and "weight_ok" in x["top_names"] and "size_ok" in x["top_names"],
        )
        if c is None:
            return False, "尚未找到 5-7-4 填空題作答（請保留 weight、dimension、weight_ok、size_ok）"
        live = _prune_dead_tree(c["tree"])
        if not any(isinstance(n, ast.If) and _has_ast_type(n.test, ast.And) for n in ast.walk(live)):
            return False, "請在 if 條件中以 and 聯合審查 weight_ok 與 size_ok"
        ok, ns, out, err = _run_override_sandbox(c["tree"])
        if not ok or ns.get("weight_ok") is not True or ns.get("size_ok") is not True or "免費托運" not in out:
            return False, f"原測資 (21, 150) 應兩旗標皆 True 且准予免費托運（目前：{err or out.strip()}）"
        for ov, exp_w, exp_s, exp_txt in (
            ({"weight": 23, "dimension": 158}, True, True, "免費托運"),
            ({"weight": 24, "dimension": 150}, False, True, "超額行李費"),
            ({"weight": 21, "dimension": 159}, True, False, "超額行李費"),
            ({"weight": 30, "dimension": 200}, False, False, "超額行李費"),
        ):
            ok, ns, out, err = _run_override_sandbox(c["tree"], ov)
            if not ok or ns.get("weight_ok") is not exp_w or ns.get("size_ok") is not exp_s or exp_txt not in out:
                return False, f"覆寫 {ov} 結果不符預期（weight_ok={ns.get('weight_ok')}, size_ok={ns.get('size_ok')}）"
        return True, "5-7-4 填空通過！"

    def _chk_574_prac():
        c = _find_work_cell(
            "# 獎助學金雙指標審查：",
            lambda x: _has_call(x["tree"], "input") and "APPROVED" in x["unparsed"] and "REJECTED" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-7-4 練習題作答（獎助學金雙指標審查）"
        return _check_io_cases(c["tree"], [
            (["85 35"], ["APPROVED"]),
            (["80 30"], ["APPROVED"]),
            (["79 35"], ["REJECTED"]),
            (["90 29"], ["REJECTED"]),
            (["90 20"], ["REJECTED"]),
            (["50 10"], ["REJECTED"]),
        ])

    def _chk_574_chal():
        c = _find_work_cell(
            "# 三合一健康指數檢驗：",
            lambda x: _has_call(x["tree"], "input") and "ALL HEALTHY" in x["unparsed"] and "NEED CHECK" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-7-4 挑戰題作答（三合一健康指數檢驗）"
        return _check_io_cases(c["tree"], [
            (["60 60 60"], ["ALL HEALTHY"]),
            (["80 90 75"], ["ALL HEALTHY"]),
            (["59 80 90"], ["NEED CHECK"]),
            (["80 59 90"], ["NEED CHECK"]),
            (["80 90 59"], ["NEED CHECK"]),
            (["40 50 30"], ["NEED CHECK"]),
        ])

    def _chk_575_demo():
        c = _find_demo_cell(lambda x: "demo_tg2" in x["top_names"] and "demo_sol" in x["top_names"])
        if c is None:
            return False, "請執行 5-7-5 範例格（含 demo_tg2 與 demo_sol）"
        ok, ns, out, err = _run_override_sandbox(c["tree"])
        if not ok:
            return False, f"範例格執行錯誤：{err}"
        if ns.get("demo_sol") is True and _nonempty_lines(out) == ["DIVISIBLE BY 3", "DIVISIBLE BY 5"]:
            return True, "5-7-5 範例已執行通過！"
        return False, "範例執行結果不符預期"

    def _chk_575_fill():
        c = _find_work_cell(
            "# 數值特性多重符合與無解防禦：",
            lambda x: "val_num" in x["top_names"] and "has_match" in x["top_names"],
        )
        if c is None:
            return False, "尚未找到 5-7-5 填空題作答（請保留 val_num 與 has_match）"
        ok, ns, out, err = _run_override_sandbox(c["tree"])
        if not ok or ns.get("has_match") is not False or _nonempty_lines(out) != ["IMPOSSIBLE"]:
            return False, f"原測資 val_num=7 應得 has_match=False 且輸出 ['IMPOSSIBLE']（目前：{_nonempty_lines(out) if ok else err}）"
        for val, exp_f, exp_out in (
            (15, True, ["LARGE"]),
            (0, True, ["ZERO"]),
            (-5, False, ["IMPOSSIBLE"]),
        ):
            ok, ns, out, err = _run_override_sandbox(c["tree"], {"val_num": val})
            if not ok or ns.get("has_match") is not exp_f or _nonempty_lines(out) != exp_out:
                return False, f"覆寫 val_num={val} 結果不符預期（has_match={ns.get('has_match') if ok else err}, out={_nonempty_lines(out)}）"
        return True, "5-7-5 填空通過！"

    def _chk_575_prac():
        c = _find_work_cell(
            "# 幸運數字因數匹配與無解防禦：",
            lambda x: _has_call(x["tree"], "input") and "LUCKY TWO" in x["unparsed"] and "LUCKY THREE" in x["unparsed"] and "IMPOSSIBLE" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-7-5 練習題作答（幸運數字因數匹配與無解防禦）"
        return _check_io_cases(c["tree"], [
            (["6"], ["LUCKY TWO", "LUCKY THREE"]),
            (["4"], ["LUCKY TWO"]),
            (["9"], ["LUCKY THREE"]),
            (["5"], ["IMPOSSIBLE"]),
            (["1"], ["IMPOSSIBLE"]),
            (["12"], ["LUCKY TWO", "LUCKY THREE"]),
        ])

    def _chk_575_chal():
        c = _find_work_cell(
            "# 區間命中與無解防禦大挑戰：",
            lambda x: _has_call(x["tree"], "input") and "RANGE A" in x["unparsed"] and "RANGE B" in x["unparsed"] and "RANGE C" in x["unparsed"] and "IMPOSSIBLE" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-7-5 挑戰題作答（區間命中與無解防禦大挑戰）"
        return _check_io_cases(c["tree"], [
            (["1"], ["RANGE A"]),
            (["5"], ["RANGE A"]),
            (["6"], ["IMPOSSIBLE"]),
            (["9"], ["IMPOSSIBLE"]),
            (["10"], ["RANGE B"]),
            (["15"], ["RANGE B"]),
            (["16"], ["IMPOSSIBLE"]),
            (["20"], ["RANGE C"]),
            (["25"], ["RANGE C"]),
            (["26"], ["IMPOSSIBLE"]),
            (["0"], ["IMPOSSIBLE"]),
        ])

    test_cases = [
        ("5-7-1", "範例題", "旗標變數定義與立旗範例", 5, _chk_571_demo, "請執行 5-7-1 範例格", ("demo_found",)),
        ("5-7-1", "填空題", "違規記錄旗標 has_vltn", 5, _chk_571_fill, "填入 False 與 True", ("has_vltn",)),
        ("5-7-1", "練習題", "特殊幸運號碼偵測旗標", 5, _chk_571_prac, "以布林旗標檢查任一數等於 7", ()),
        ("5-7-1", "挑戰題", "負數警報旗標", 5, _chk_571_chal, "以布林旗標檢查任一數小於 0", ()),
        ("5-7-2", "範例題", "旗標單向鎖定範例", 5, _chk_572_demo, "請執行 5-7-2 範例格", ("demo_fnd",)),
        ("5-7-2", "填空題", "質數候選除數旗標", 5, _chk_572_fill, "命中時將 has_factor 設為 True", ("has_factor",)),
        ("5-7-2", "練習題", "門檻及格旗標鎖定", 5, _chk_572_prac, "單向立旗勿用 else 重置 False", ()),
        ("5-7-2", "挑戰題", "超標警報單向鎖定", 5, _chk_572_chal, "單向立旗後輸出 ALARM 或 ALL NORMAL", ()),
        ("5-7-3", "範例題", "單一出口原則架構範例", 5, _chk_573_demo, "請執行 5-7-3 範例格", ("demo_stts",)),
        ("5-7-3", "填空題", "單一出口門票定價", 5, _chk_573_fill, "末端印出最終 prc057", ("prc057",)),
        ("5-7-3", "練習題", "數值特性標籤單一輸出", 5, _chk_573_prac, "程式末端以單一 print() 輸出標籤", ()),
        ("5-7-3", "挑戰題", "購物折扣標籤單一出口", 5, _chk_573_chal, "程式末端以單一 print() 輸出折扣碼", ()),
        ("5-7-4", "範例題", "多旗標狀態組合範例", 5, _chk_574_demo, "請執行 5-7-4 範例格", ("demo_lenok",)),
        ("5-7-4", "填空題", "航空托運行李雙重合格會審", 5, _chk_574_fill, "填入 weight <= 23 與 and", ("weight_ok",)),
        ("5-7-4", "練習題", "獎助學金雙指標審查", 5, _chk_574_prac, "兩指標皆達標輸出 APPROVED", ()),
        ("5-7-4", "挑戰題", "三合一健康指數檢驗", 5, _chk_574_chal, "三項皆 >= 60 輸出 ALL HEALTHY", ()),
        ("5-7-5", "範例題", "IMPOSSIBLE 無解防禦範例", 5, _chk_575_demo, "請執行 5-7-5 範例格", ("demo_sol",)),
        ("5-7-5", "填空題", "數值特性多重符合與無解防禦", 5, _chk_575_fill, "填入 has_match 完成無解防禦", ("has_match",)),
        ("5-7-5", "練習題", "幸運數字因數匹配與無解防禦", 5, _chk_575_prac, "使用獨立 if 立旗，未命中印 IMPOSSIBLE", ()),
        ("5-7-5", "挑戰題", "區間命中與無解防禦大挑戰", 5, _chk_575_chal, "判斷三區間，皆未命中印 IMPOSSIBLE", ()),
    ]

    pass_count = 0
    item_results = []
    item_outputs = []

    for uid, qtype, name, pts, fn, hint, watch in test_cases:
        ok, msg = fn()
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通旗標變數、單一出口與無解防禦，考場零 WA！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，狀態控制觀念清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 5-7：旗標變數、單一出口與無解防禦 —— 自動評分報告")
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
        "unit": "5-7",
        "unit_title": "旗標變數、單一出口與無解防禦",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_5_7.py",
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
auto_grade_unit_5_7()

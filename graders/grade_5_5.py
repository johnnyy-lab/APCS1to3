# ==============================================================================
# 🧪 《PythAPCS123》單元 5-5：單向、雙向與多向條件分支（if/elif/else） —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_5_5.py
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
NOTEBOOK_FILE = "PythAPCS123_5-5_branching_if_elif_else.ipynb"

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



def auto_grade_unit_5_5(env=None):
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

    def _if_body_assigns(live, target_name):
        for n in ast.walk(live):
            if isinstance(n, ast.If):
                for s in n.body:
                    if isinstance(s, ast.Assign):
                        if any(isinstance(t, ast.Name) and t.id == target_name for t in s.targets):
                            return True
                    elif isinstance(s, ast.AugAssign) and isinstance(s.target, ast.Name) and s.target.id == target_name:
                        return True
        return False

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
        "# 體育選拔賽成績破紀錄獎勵發放：",
        "# 超速警示器：",
        "# 帳戶提款餘額扣除檢驗：",
        "# 奇數偶數判定印出器：",
        "# 門票年齡分流系統：",
        "# 比賽勝負判定：",
        "# 水質酸鹼度三向分級：",
        "# 遊戲戰力階級判定：",
        "# 交通號誌燈號指引：",
        "# 停車費優惠方案（會員與非會員二選一互斥）：",
        "# 體重 BMI 狀態分級：",
        "# 單字長度等級分類：",
        "# 單行極大值更新：",
        "# 差值下限防禦：",
        "# 最小值單行三數連續更新：",
    )

    def _chk_551_demo():
        c = _find_demo_cell(lambda x: "demo_bill" in x["top_names"])
        if c is None:
            return False, "請執行 5-5-1 範例格（含 demo_bill）"
        ok, ns, out, err = _run_override_sandbox(c["tree"])
        if not ok:
            return False, f"範例格執行錯誤：{err}"
        if ns.get("demo_bill") == 1150 and "1150" in out:
            return True, "5-5-1 範例已執行通過！"
        return False, "範例執行結果不符預期（demo_bill 應為 1150）"

    def _chk_551_fill():
        c = _find_work_cell(
            "# 體育選拔賽成績破紀錄獎勵發放：",
            lambda x: "sc055" in x["top_names"] and "bns_mdl" in x["top_names"] and _has_ast_type(x["tree"], ast.If),
        )
        if c is None:
            return False, "尚未找到 5-5-1 填空題作答（請保留 sc055、bns_mdl 並填入 if 與冒號 :）"
        live = _prune_dead_tree(c["tree"])
        if not (_has_ast_type(live, ast.If) and _if_body_assigns(live, "bns_mdl")):
            return False, "請使用 if 條件判斷並在 if 區塊內更新 bns_mdl"
        ok, ns, _out, err = _run_override_sandbox(c["tree"])
        if not ok or ns.get("bns_mdl") != 1:
            return False, f"原測資 sc055=98 時 bns_mdl 應為 1（目前：{ns.get('bns_mdl') if ok else err}）"
        for val, exp in ((95, 0), (96, 1), (80, 0)):
            ok, ns, _out, err = _run_override_sandbox(c["tree"], {"sc055": val})
            if not ok or ns.get("bns_mdl") != exp:
                return False, f"覆寫 sc055={val} 時 bns_mdl 應為 {exp}（目前：{ns.get('bns_mdl') if ok else err}）"
        return True, "5-5-1 填空通過！"

    def _chk_551_prac():
        c = _find_work_cell(
            "# 超速警示器：",
            lambda x: _has_call(x["tree"], "input") and _has_ast_type(x["tree"], ast.If) and "SPEEDING" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-5-1 練習題作答（超速警示器）"
        if not _has_ast_type(_prune_dead_tree(c["tree"]), ast.If):
            return False, "請使用單向 if 判斷是否超速"
        return _check_io_cases(c["tree"], [
            (["75"], ["75", "SPEEDING"]),
            (["61"], ["61", "SPEEDING"]),
            (["60"], ["60"]),
            (["50"], ["50"]),
        ])

    def _chk_551_chal():
        c = _find_work_cell(
            "# 帳戶提款餘額扣除檢驗：",
            lambda x: _has_call(x["tree"], "input") and _has_ast_type(x["tree"], ast.If) and "SPEEDING" not in x["unparsed"] and ("balance" in x["top_names"] or "1000" in x["unparsed"]),
        )
        if c is None:
            return False, "尚未找到 5-5-1 挑戰題作答（帳戶提款餘額扣除檢驗）"
        if not _has_ast_type(_prune_dead_tree(c["tree"]), ast.If):
            return False, "請使用 if 判斷提款金額是否小於等於餘額"
        return _check_io_cases(c["tree"], [
            (["300"], ["700"]),
            (["1000"], ["0"]),
            (["1001"], ["1000"]),
            (["0"], ["1000"]),
        ])

    def _chk_552_demo():
        c = _find_demo_cell(lambda x: "demo_a055" in x["top_names"] and "demo_sc055" in x["top_names"])
        if c is None:
            return False, "請執行 5-5-2 範例格（含 demo_a055 與 demo_sc055）"
        ok, ns, out, err = _run_override_sandbox(c["tree"])
        if not ok:
            return False, f"範例格執行錯誤：{err}"
        if ns.get("demo_c") == 15 and ns.get("demo_d") == 8 and "FAIL" in out:
            return True, "5-5-2 範例已執行通過！"
        return False, "範例執行結果不符預期"

    def _chk_552_fill():
        c = _find_work_cell(
            "# 奇數偶數判定印出器：",
            lambda x: "num055" in x["top_names"] and _has_if_else(x["tree"]),
        )
        if c is None:
            return False, "尚未找到 5-5-2 填空題作答（請保留 num055 並填入 if 與 else:）"
        if not _has_if_else(_prune_dead_tree(c["tree"])):
            return False, "請使用 if-else 雙向選擇架構"
        ok, _ns, out, err = _run_override_sandbox(c["tree"])
        if not ok or _nonempty_lines(out) != ["ODD"]:
            return False, f"原測資 num055=17 應輸出 ['ODD']（目前：{_nonempty_lines(out) if ok else err}）"
        for val, exp in ((18, ["EVEN"]), (0, ["EVEN"]), (-3, ["ODD"])):
            ok, _ns, out, err = _run_override_sandbox(c["tree"], {"num055": val})
            if not ok or _nonempty_lines(out) != exp:
                return False, f"覆寫 num055={val} 應輸出 {exp}（目前：{_nonempty_lines(out) if ok else err}）"
        return True, "5-5-2 填空通過！"

    def _chk_552_prac():
        c = _find_work_cell(
            "# 門票年齡分流系統：",
            lambda x: _has_call(x["tree"], "input") and _has_ast_type(x["tree"], ast.If) and "100" in x["unparsed"] and "250" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-5-2 練習題作答（門票年齡分流系統）"
        if not _has_ast_type(_prune_dead_tree(c["tree"]), ast.If):
            return False, "請使用 if-else 判定門票金額"
        return _check_io_cases(c["tree"], [
            (["10"], ["100"]),
            (["11"], ["100"]),
            (["12"], ["250"]),
            (["15"], ["250"]),
            (["0"], ["100"]),
        ])

    def _chk_552_chal():
        c = _find_work_cell(
            "# 比賽勝負判定：",
            lambda x: _has_call(x["tree"], "input") and _has_ast_type(x["tree"], ast.If) and "Team A Wins" in x["unparsed"] and "Team B Wins" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-5-2 挑戰題作答（比賽勝負判定）"
        if not _has_ast_type(_prune_dead_tree(c["tree"]), ast.If):
            return False, "請使用 if-else 判定比賽勝負"
        return _check_io_cases(c["tree"], [
            (["85 70"], ["Team A Wins"]),
            (["60 95"], ["Team B Wins"]),
            (["1 0"], ["Team A Wins"]),
            (["-5 -2"], ["Team B Wins"]),
        ])

    def _chk_553_demo():
        c = _find_demo_cell(lambda x: "demo_s0559" in x["top_names"] and "demo_x055" in x["top_names"])
        if c is None:
            return False, "請執行 5-5-3 範例格（含 demo_s0559 與 demo_x055）"
        ok, ns, out, err = _run_override_sandbox(c["tree"])
        if not ok:
            return False, f"範例格執行錯誤：{err}"
        if ns.get("demo_grade") == "B" and "ZERO" in out:
            return True, "5-5-3 範例已執行通過！"
        return False, "範例執行結果不符預期"

    def _chk_553_fill():
        c = _find_work_cell(
            "# 水質酸鹼度三向分級：",
            lambda x: "ph055" in x["top_names"] and "water_type" in x["top_names"] and _has_elif(x["tree"]),
        )
        if c is None:
            return False, "尚未找到 5-5-3 填空題作答（請填入 elif 與 else:）"
        if not _has_elif(_prune_dead_tree(c["tree"])):
            return False, "請使用 if-elif-else 三向互斥架構"
        ok, ns, _out, err = _run_override_sandbox(c["tree"])
        if not ok or ns.get("water_type") != "NEUTRAL":
            return False, f"原測資 ph055=7.0 時 water_type 應為 'NEUTRAL'（目前：{ns.get('water_type') if ok else err}）"
        for val, exp in ((6.5, "ACID"), (8.2, "ALKALINE"), (7, "NEUTRAL")):
            ok, ns, _out, err = _run_override_sandbox(c["tree"], {"ph055": val})
            if not ok or ns.get("water_type") != exp:
                return False, f"覆寫 ph055={val} 時 water_type 應為 {exp!r}（目前：{ns.get('water_type') if ok else err}）"
        return True, "5-5-3 填空通過！"

    def _chk_553_prac():
        c = _find_work_cell(
            "# 遊戲戰力階級判定：",
            lambda x: _has_call(x["tree"], "input") and _has_ast_type(x["tree"], ast.If) and "LEGEND" in x["unparsed"] and "NOVICE" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-5-3 練習題作答（遊戲戰力階級判定）"
        if not _has_ast_type(_prune_dead_tree(c["tree"]), ast.If):
            return False, "請使用 if-elif-else 階梯判定戰力階級"
        return _check_io_cases(c["tree"], [
            (["1000"], ["LEGEND"]),
            (["999"], ["MASTER"]),
            (["850"], ["MASTER"]),
            (["500"], ["MASTER"]),
            (["499"], ["WARRIOR"]),
            (["100"], ["WARRIOR"]),
            (["99"], ["NOVICE"]),
            (["50"], ["NOVICE"]),
            (["0"], ["NOVICE"]),
        ])

    def _chk_553_chal():
        c = _find_work_cell(
            "# 交通號誌燈號指引：",
            lambda x: _has_call(x["tree"], "input") and _has_ast_type(x["tree"], ast.If) and "STOP" in x["unparsed"] and "INVALID" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-5-3 挑戰題作答（交通號誌燈號指引）"
        if not _has_ast_type(_prune_dead_tree(c["tree"]), ast.If):
            return False, "請使用 if-elif-else 判定燈號顏色"
        return _check_io_cases(c["tree"], [
            (["R"], ["STOP"]),
            (["Y"], ["CAUTION"]),
            (["G"], ["GO"]),
            (["B"], ["INVALID"]),
            (["r"], ["INVALID"]),
            (["X"], ["INVALID"]),
        ])

    def _chk_554_demo():
        c = _find_demo_cell(lambda x: "demo_sc10" in x["top_names"] and "demo_c055" in x["top_names"])
        if c is None:
            return False, "請執行 5-5-4 範例格（含 demo_sc10 與 demo_c055）"
        ok, ns, _out, err = _run_override_sandbox(c["tree"])
        if not ok:
            return False, f"範例格執行錯誤：{err}"
        if ns.get("demo_w055") == "Pass" and ns.get("demo_c055") == "A":
            return True, "5-5-4 範例已執行通過！"
        return False, "範例執行結果不符預期"

    def _chk_554_fill():
        c = _find_work_cell(
            "# 停車費優惠方案（會員與非會員二選一互斥）：",
            lambda x: "mmbr" in x["top_names"] and "spent" in x["top_names"] and "discount_fee" in x["top_names"],
        )
        if c is None:
            return False, "尚未找到 5-5-4 填空題作答（請保留 mmbr、spent、discount_fee）"
        if not _has_elif(_prune_dead_tree(c["tree"])):
            return False, "請填入互斥關鍵字 elif（避免寫成獨立 if 造成覆蓋！）"
        ok, ns, _out, err = _run_override_sandbox(c["tree"])
        if not ok or ns.get("discount_fee") != 50:
            return False, f"原測資 mmbr=True, spent=800 時 discount_fee 應為 50（目前：{ns.get('discount_fee') if ok else err}）"
        for ov, exp in (({"mmbr": True, "spent": 100}, 50), ({"mmbr": False, "spent": 500}, 80), ({"mmbr": False, "spent": 499}, 120)):
            ok, ns, _out, err = _run_override_sandbox(c["tree"], ov)
            if not ok or ns.get("discount_fee") != exp:
                return False, f"覆寫 {ov} 時 discount_fee 應為 {exp}（目前：{ns.get('discount_fee') if ok else err}）"
        return True, "5-5-4 填空通過！"

    def _chk_554_prac():
        c = _find_work_cell(
            "# 體重 BMI 狀態分級：",
            lambda x: _has_call(x["tree"], "input") and _has_ast_type(x["tree"], ast.If) and "OBESE" in x["unparsed"] and "UNDERWEIGHT" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-5-4 練習題作答（體重 BMI 狀態分級）"
        if not _has_ast_type(_prune_dead_tree(c["tree"]), ast.If):
            return False, "請使用 if-elif-else 互斥階梯判定 BMI"
        return _check_io_cases(c["tree"], [
            (["27.0"], ["OBESE"]),
            (["26.9"], ["OVERWEIGHT"]),
            (["25.4"], ["OVERWEIGHT"]),
            (["24.0"], ["OVERWEIGHT"]),
            (["23.9"], ["NORMAL"]),
            (["21.0"], ["NORMAL"]),
            (["18.5"], ["NORMAL"]),
            (["18.4"], ["UNDERWEIGHT"]),
        ])

    def _chk_554_chal():
        c = _find_work_cell(
            "# 單字長度等級分類：",
            lambda x: _has_call(x["tree"], "input") and _has_ast_type(x["tree"], ast.If) and "LONG" in x["unparsed"] and "SHORT" in x["unparsed"],
        )
        if c is None:
            return False, "尚未找到 5-5-4 挑戰題作答（單字長度等級分類）"
        if not _has_ast_type(_prune_dead_tree(c["tree"]), ast.If):
            return False, "請使用 if-elif-else 判定單字長度等級"
        return _check_io_cases(c["tree"], [
            (["abcdefghij"], ["LONG"]),
            (["abcdefghi"], ["MEDIUM"]),
            (["abcde"], ["MEDIUM"]),
            (["abcd"], ["SHORT"]),
            (["a"], ["SHORT"]),
        ])

    def _chk_555_demo():
        c = _find_demo_cell(lambda x: "demo_a3" in x["top_names"] and "demo_x11" in x["top_names"])
        if c is None:
            return False, "請執行 5-5-5 範例格（含 demo_a3 與 demo_x11）"
        ok, ns, _out, err = _run_override_sandbox(c["tree"])
        if not ok:
            return False, f"範例格執行錯誤：{err}"
        if ns.get("demo_c") == 8 and ns.get("demo_x11") == 42:
            return True, "5-5-5 範例已執行通過！"
        return False, "範例執行結果不符預期"

    def _chk_555_fill():
        c = _find_work_cell(
            "# 單行極大值更新：",
            lambda x: "max_score" in x["top_names"] and "new_score" in x["top_names"] and _has_ast_type(x["tree"], ast.If),
        )
        if c is None:
            return False, "尚未找到 5-5-5 填空題作答（請保留 max_score、new_score 並填入 if 與 new_score）"
        live = _prune_dead_tree(c["tree"])
        if not (_has_ast_type(live, ast.If) and _if_body_assigns(live, "max_score")):
            return False, "請使用單行 if 判斷並在 if 區塊內更新 max_score（勿只呼叫 max()）"
        ok, ns, _out, err = _run_override_sandbox(c["tree"])
        if not ok or ns.get("max_score") != 88:
            return False, f"原測資 max_score=70, new_score=88 時 max_score 應為 88（目前：{ns.get('max_score') if ok else err}）"
        for ov, exp in (({"max_score": 90, "new_score": 88}, 90), ({"max_score": 70, "new_score": 70}, 70), ({"max_score": -10, "new_score": -3}, -3)):
            ok, ns, _out, err = _run_override_sandbox(c["tree"], ov)
            if not ok or ns.get("max_score") != exp:
                return False, f"覆寫 {ov} 時 max_score 應為 {exp}（目前：{ns.get('max_score') if ok else err}）"
        return True, "5-5-5 填空通過！"

    def _chk_555_prac():
        c = _find_work_cell(
            "# 差值下限防禦：",
            lambda x: _has_call(x["tree"], "input") and _has_ast_type(x["tree"], ast.If) and "diff" in x["top_names"],
        )
        if c is None:
            return False, "尚未找到 5-5-5 練習題作答（差值下限防禦）"
        if not _has_ast_type(_prune_dead_tree(c["tree"]), ast.If):
            return False, "請使用 if 判斷 diff < 0 時設為 0"
        return _check_io_cases(c["tree"], [
            (["10 3"], ["7"]),
            (["5 9"], ["0"]),
            (["4 4"], ["0"]),
            (["-2 -8"], ["6"]),
            (["-8 -2"], ["0"]),
        ])

    def _chk_555_chal():
        c = _find_work_cell(
            "# 最小值單行三數連續更新：",
            lambda x: _has_call(x["tree"], "input") and _count_if(x["tree"]) >= 2,
        )
        if c is None:
            return False, "尚未找到 5-5-5 挑戰題作答（請依題意連續使用至少 2 個 if 更新最小值）"
        live = _prune_dead_tree(c["tree"])
        if _count_if(live) < 2 or _has_call(live, "min") or _has_call(live, "sorted"):
            return False, "請依題意使用兩行 if 連續更新最小值（勿呼叫 min() 或 sorted()）"
        return _check_io_cases(c["tree"], [
            (["5 2 9"], ["2"]),
            (["8 6 1"], ["1"]),
            (["3 7 9"], ["3"]),
            (["-5 -10 -2"], ["-10"]),
            (["4 4 4"], ["4"]),
        ])

    test_cases = [
        ("5-5-1", "範例題", "單向 if 滿千折百範例", 5, _chk_551_demo, "請執行 5-5-1 範例格", ("demo_bill",)),
        ("5-5-1", "填空題", "單向 if 破紀錄獎勵", 5, _chk_551_fill, "填入 if 與冒號 :", ("bns_mdl",)),
        ("5-5-1", "練習題", "超速警示器", 5, _chk_551_prac, "印出車速，超過 60 再印 SPEEDING", ()),
        ("5-5-1", "挑戰題", "帳戶提款餘額扣除檢驗", 5, _chk_551_chal, "withdraw <= balance 時扣款並印餘額", ()),
        ("5-5-2", "範例題", "雙向 if-else 與及格範例", 5, _chk_552_demo, "請執行 5-5-2 範例格", ("demo_c",)),
        ("5-5-2", "填空題", "奇數偶數判定印出器", 5, _chk_552_fill, "填入 if 與 else:", ("num055",)),
        ("5-5-2", "練習題", "門票年齡分流系統", 5, _chk_552_prac, "未滿 12 歲 100 元，否則 250 元", ()),
        ("5-5-2", "挑戰題", "比賽勝負判定", 5, _chk_552_chal, "輸出 Team A Wins 或 Team B Wins", ()),
        ("5-5-3", "範例題", "多向 if-elif-else 等第範例", 5, _chk_553_demo, "請執行 5-5-3 範例格", ("demo_grade",)),
        ("5-5-3", "填空題", "水質酸鹼度三向分級", 5, _chk_553_fill, "填入 elif 與 else:", ("water_type",)),
        ("5-5-3", "練習題", "遊戲戰力階級判定", 5, _chk_553_prac, "依戰力區間輸出 LEGEND/MASTER/WARRIOR/NOVICE", ()),
        ("5-5-3", "挑戰題", "交通號誌燈號指引", 5, _chk_553_chal, "R/Y/G 對應 STOP/CAUTION/GO，其餘 INVALID", ()),
        ("5-5-4", "範例題", "獨立 if 與互斥 elif 差異範例", 5, _chk_554_demo, "請執行 5-5-4 範例格", ("demo_c055",)),
        ("5-5-4", "填空題", "停車費優惠方案互斥", 5, _chk_554_fill, "填入互斥關鍵字 elif", ("discount_fee",)),
        ("5-5-4", "練習題", "體重 BMI 狀態分級", 5, _chk_554_prac, "使用 if-elif-else 輸出唯一 BMI 分級", ()),
        ("5-5-4", "挑戰題", "單字長度等級分類", 5, _chk_554_chal, "依長度輸出 LONG/MEDIUM/SHORT", ()),
        ("5-5-5", "範例題", "單行 if 與絕對值範例", 5, _chk_555_demo, "請執行 5-5-5 範例格", ("demo_x11",)),
        ("5-5-5", "填空題", "單行極大值更新", 5, _chk_555_fill, "填入 if 與 new_score", ("max_score",)),
        ("5-5-5", "練習題", "差值下限防禦", 5, _chk_555_prac, "diff < 0 時設為 0 並輸出", ()),
        ("5-5-5", "挑戰題", "最小值單行三數連續更新", 5, _chk_555_chal, "使用兩次 if 連續更新最小值", ()),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 if／elif／else 互斥分支控制，考場零 WA！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，條件分支觀念清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 5-5：單向、雙向與多向條件分支（if/elif/else） —— 自動評分報告")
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
        "unit": "5-5",
        "unit_title": "單向、雙向與多向條件分支（if/elif/else）",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_5_5.py",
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
auto_grade_unit_5_5()

# ==============================================================================
# 🧪 《PythAPCS123》單元 15-6：流量（f606） —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_15_6.py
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
NOTEBOOK_FILE = "PythAPCS123_15-6_traffic_cost_apcs_f606.ipynb"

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


def _check_solve_traffic(g):
    """15-6 對拍題：僅讀取學生實作之 solve_f606_stream，嚴禁讀取解答庫。"""
    import copy
    import signal
    import threading

    fn = g.get("solve_f606_stream")
    if not callable(fn):
        return False, "找不到解題函式 solve_f606_stream，請在 15.6.7 挑戰題儲存格（cell#36）點擊播放鍵執行！"
    code = getattr(fn, "__code__", None)
    if code is not None and "___" in getattr(code, "co_names", ()):
        return False, "solve_f606_stream 內尚有未填寫的 ___，請補完後再執行！"

    cases = [
        ((2, 3, 3, [[30, 23, 23], [5, 25, 3]], [[0, 0], [0, 1], [0, 2]]), 217),
        (
            (
                3,
                4,
                5,
                [[500, 400, 800, 200], [500, 400, 100, 600], [450, 420, 800, 790]],
                [[0, 0, 0], [0, 1, 2], [0, 2, 2], [2, 1, 2], [1, 1, 1]],
            ),
            13470,
        ),
        ((1, 1, 1, [[999]], [[0]]), 999),
        ((1, 2, 1, [[0, 1000]], [[0]]), 3000),
        ((1, 2, 1, [[0, 1001]], [[0]]), 3002),
        ((3, 2, 1, [[0, 600], [0, 600], [100, 0]], [[0, 0, 1]]), 3700),
    ]
    hint = "請檢查：同站是不是只加流量本身？1000 以內的跨站是不是乘 3？超過 1000 是不是先加 3000，再把超出的部分乘 2？"
    got = None
    for args, expect in cases:
        has_alarm = hasattr(signal, "alarm") and hasattr(signal, "SIGALRM")
        is_main = threading.current_thread() is threading.main_thread()
        can_alarm = has_alarm and is_main
        old_handler = None
        if can_alarm:
            try:
                old_handler = signal.signal(
                    signal.SIGALRM,
                    lambda s, f: (_ for _ in ()).throw(TimeoutError("函式執行逾時（可能陷入死迴圈）")),
                )
                signal.alarm(2)
            except (ValueError, OSError):
                can_alarm = False
        try:
            call_args = copy.deepcopy(args)
            got = fn(*call_args)
        except RecursionError:
            return False, "函式執行超出遞迴深度上限，請檢查終止條件"
        except TimeoutError as te:
            return False, str(te)
        except Exception as exc:
            return False, f"{type(exc).__name__}: {exc}"
        finally:
            if can_alarm:
                try:
                    signal.alarm(0)
                    if old_handler is not None:
                        signal.signal(signal.SIGALRM, old_handler)
                except (ValueError, OSError):
                    pass

        if type(got) is not int or got != expect:
            n, m, k, q, schemes = args
            return False, (
                f"第一筆不符：輸入 n={n}, m={m}, k={k}, queries={q!r}, schemes={schemes!r}，"
                f"你的回傳 {got!r}，預期整數 {expect}。{hint}"
            )
    return True, f"六組官方範例與邊界測資全數通過！最低傳輸費用正確（最後一組 {got}）。"


def auto_grade_unit_15_6(env=None):
    import ast
    import copy
    import io
    import contextlib
    import signal
    import threading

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

    def _collect_assign_targets(target):
        names = []
        if isinstance(target, ast.Name):
            names.append(target.id)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for elt in target.elts:
                names.extend(_collect_assign_targets(elt))
        elif isinstance(target, ast.Starred):
            names.extend(_collect_assign_targets(target.value))
        return names

    def _run_cell_sandbox(tree, overrides=None):
        """在乾淨命名空間中執行 AST，並可依 overrides 覆寫首次宣告之頂層變數。"""
        mod = copy.deepcopy(tree)
        applied = set()
        if overrides:
            new_body = []
            for stmt in mod.body:
                new_body.append(stmt)
                targets = []
                if isinstance(stmt, ast.Assign):
                    for t in stmt.targets:
                        targets.extend(_collect_assign_targets(t))
                elif isinstance(stmt, ast.AnnAssign):
                    targets.extend(_collect_assign_targets(stmt.target))
                for name in targets:
                    if name in overrides and name not in applied:
                        assign_node = ast.Assign(
                            targets=[ast.Name(id=name, ctx=ast.Store())],
                            value=ast.parse(repr(overrides[name]), mode="eval").body,
                        )
                        new_body.append(assign_node)
                        applied.add(name)
            mod.body = new_body
            ast.fix_missing_locations(mod)
            if applied != set(overrides):
                return False, {}, "缺少題目初始輸入變數，請保留原本的初始變數宣告。"
        has_alarm = hasattr(signal, "alarm") and hasattr(signal, "SIGALRM")
        is_main = threading.current_thread() is threading.main_thread()
        can_alarm = has_alarm and is_main
        old_handler = None
        if can_alarm:
            try:
                old_handler = signal.signal(
                    signal.SIGALRM,
                    lambda s, f: (_ for _ in ()).throw(TimeoutError("程式碼執行逾時（可能陷入死迴圈）")),
                )
                signal.alarm(2)
            except (ValueError, OSError):
                can_alarm = False
        sandbox = {"__name__": "__grader_sandbox__"}
        buf = io.StringIO()
        try:
            code_obj = compile(mod, "<cell>", "exec")
            with contextlib.redirect_stdout(buf):
                exec(code_obj, sandbox)
            return True, sandbox, buf.getvalue()
        except RecursionError:
            return False, {}, "程式碼執行超出遞迴深度上限，請檢查終止條件"
        except TimeoutError as te:
            return False, {}, str(te)
        except Exception as exc:
            return False, {}, f"{type(exc).__name__}: {exc}"
        finally:
            if can_alarm:
                try:
                    signal.alarm(0)
                    if old_handler is not None:
                        signal.signal(signal.SIGALRM, old_handler)
                except (ValueError, OSError):
                    pass

    def _is_plain_int(val):
        return type(val) is int

    def _is_pos_inf_node(node):
        if isinstance(node, ast.Call):
            if (
                isinstance(node.func, ast.Name)
                and node.func.id == "float"
                and len(node.args) == 1
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
                and node.args[0].value.strip().lower() in ("inf", "+inf", "infinity", "+infinity")
            ):
                return True
        if isinstance(node, ast.Attribute) and node.attr == "inf":
            if isinstance(node.value, ast.Name) and node.value.id == "math":
                return True
        return False

    def _check_q156_3(g):
        """15-6-3 填空題：流量矩陣每一列都要是新的一條全 0 清單。"""
        cell = _latest_cell(cells, lambda c: {"m_cities", "traffic_matrix"} <= c["top_names"])
        if cell is None:
            return False, "請在 15.6.3 填空題（cell#14）寫上 [[0] * m_cities for _ in range(m_cities)]，並點擊播放鍵執行！"
        ok, sb, err = _run_cell_sandbox(cell["tree"])
        if not ok:
            return False, f"執行時發生錯誤：{err}"
        mat = sb.get("traffic_matrix")
        valid = (
            isinstance(mat, list) and len(mat) == 4
            and all(isinstance(row, list) and len(row) == 4 and all(_is_plain_int(v) and v == 0 for v in row) for row in mat)
            and len({id(row) for row in mat}) == 4
        )
        if not valid:
            return False, "traffic_matrix 必須是 4x4 全 0 的二維清單，且每一列各自獨立不共用記憶體！"
        ok2, sb2, err2 = _run_cell_sandbox(cell["tree"], overrides={"m_cities": 3})
        if not ok2:
            return False, f"代換測資執行錯誤：{err2}"
        mat2 = sb2.get("traffic_matrix")
        valid2 = (
            isinstance(mat2, list) and len(mat2) == 3
            and all(isinstance(row, list) and len(row) == 3 and all(_is_plain_int(v) and v == 0 for v in row) for row in mat2)
            and len({id(row) for row in mat2}) == 3
        )
        if not valid2:
            return False, "代換為 m_cities=3 後維度或獨立性不正確，請勿硬寫尺寸 4！"
        return True, "流量矩陣正確：不同維度下皆為獨立全 0 二維清單！"

    def _check_q156_4(g):
        """15-6-4 填空題：同站要比較 u 與 v，不能直接寫 True。"""
        cell = _latest_cell(cells, lambda c: {"u", "v", "is_same_station"} <= c["top_names"])
        if cell is None:
            return False, "請在 15.6.4 填空題（cell#19）把 ___ 換成 u == v，並點擊播放鍵執行！"
        ok, sb, err = _run_cell_sandbox(cell["tree"])
        if not ok:
            return False, f"執行時發生錯誤：{err}"
        if sb.get("is_same_station") is not True:
            return False, f"is_same_station 目前是 {sb.get('is_same_station')!r}，u=2, v=2 時應為 True。"
        for ov, exp in [
            ({"u": 2, "v": 3}, False),
            ({"u": 5, "v": 5}, True),
        ]:
            ok2, sb2, err2 = _run_cell_sandbox(cell["tree"], overrides=ov)
            if not ok2:
                return False, f"代換測資執行錯誤：{err2}"
            if sb2.get("is_same_station") is not exp:
                return False, f"當 {ov} 時 is_same_station 為 {sb2.get('is_same_station')!r}，預期 {exp!r}。請勿硬寫 True！"
        return True, "同站判定正確：三組測資皆正確比對 u == v！"

    def _check_q156_5(g):
        """15-6-5 填空題：超出 1000 的部分要乘 2，不能直接填 1000。"""
        cell = _latest_cell(cells, lambda c: {"flow_excess", "cost_excess"} <= c["top_names"])
        if cell is None:
            return False, "請在 15.6.5 填空題（cell#24）把 ___ 換成 (flow_excess - 1000) * 2，並點擊播放鍵執行！"
        ok, sb, err = _run_cell_sandbox(cell["tree"])
        if not ok:
            return False, f"執行時發生錯誤：{err}"
        val = sb.get("cost_excess")
        if not _is_plain_int(val) or val != 4000:
            return False, f"cost_excess 目前是 {val!r}，預期整數 4000（3000 + (1500 - 1000) * 2）。"
        for ov, exp in [
            ({"flow_excess": 1200}, 3400),
            ({"flow_excess": 2500}, 6000),
        ]:
            ok2, sb2, err2 = _run_cell_sandbox(cell["tree"], overrides=ov)
            if not ok2:
                return False, f"代換測資執行錯誤：{err2}"
            got2 = sb2.get("cost_excess")
            if not _is_plain_int(got2) or got2 != exp:
                return False, f"當 {ov} 時 cost_excess 為 {got2!r}，預期整數 {exp}。請勿硬寫答案！"
        return True, "超額費用正確：三組測資皆正確計算階梯費率！"

    def _check_q156_7(g):
        """15-6-7 填空題：擂台初值必須是正無窮大，不能直接寫 217。"""
        cell = _latest_cell(cells, lambda c: "ans_cost" in c["top_names"])
        if cell is None:
            return False, "請在 15.6.7 填空題（cell#34）把 ___ 換成 float('inf')，並點擊播放鍵執行！"
        first_init = None
        first_for_idx = None
        for idx, stmt in enumerate(cell["tree"].body):
            if isinstance(stmt, ast.For) and first_for_idx is None:
                first_for_idx = idx
            if first_init is None:
                if isinstance(stmt, ast.Assign):
                    if any(isinstance(t, ast.Name) and t.id == "ans_cost" for t in stmt.targets):
                        first_init = stmt.value
                elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.target.id == "ans_cost":
                    first_init = stmt.value
        if first_for_idx is None:
            return False, "請保留原本的 for 迴圈逐一比較三種花費！"
        if first_init is None or not _is_pos_inf_node(first_init):
            return False, "ans_cost 的初始值必須設成 float('inf')（或 math.inf），不能一開始就寫死 217 或其他數字！"
        for stmt in cell["tree"].body[first_for_idx + 1:]:
            if isinstance(stmt, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "ans_cost" for t in stmt.targets):
                return False, "請勿在 for 迴圈之後另外覆寫 ans_cost！"
            if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.target.id == "ans_cost":
                return False, "請勿在 for 迴圈之後另外覆寫 ans_cost！"
        ok, sb, err = _run_cell_sandbox(cell["tree"])
        if not ok:
            return False, f"執行時發生錯誤：{err}"
        val = sb.get("ans_cost")
        if not (_is_plain_int(val) and val == 217):
            return False, f"ans_cost 目前是 {val!r}，預期整數 217。"
        for test_seq, exp in [
            ([500, 123, 999], 123),
            ([888, 777, 666], 666),
        ]:
            mod = copy.deepcopy(cell["tree"])
            mod.body[first_for_idx].iter = ast.parse(repr(test_seq), mode="eval").body
            ast.fix_missing_locations(mod)
            ok2, sb2, err2 = _run_cell_sandbox(mod)
            if not ok2:
                return False, f"代換測資執行錯誤：{err2}"
            got2 = sb2.get("ans_cost")
            if not (_is_plain_int(got2) and got2 == exp):
                return False, f"當候選花費改為 {test_seq!r} 時，ans_cost 為 {got2!r}，預期整數 {exp}。請勿硬寫 217！"
        return True, "擂台初值與比較邏輯正確：三組候選資料皆正確挑出最小值！"

    def _check_q156_8(g):
        """15-6-8 填空題：最壞操作次數要寫出算式，不能直接填 250000。"""
        cell = _latest_cell(cells, lambda c: "max_ops" in c["top_names"])
        if cell is None:
            return False, "請在 15.6.8 填空題（cell#39）把 ___ 換成 50 * (50 * 50 + 50 * 50)，並點擊播放鍵執行！"
        assign_rhs = None
        for stmt in cell["tree"].body:
            if isinstance(stmt, ast.Assign):
                if any(isinstance(t, ast.Name) and t.id == "max_ops" for t in stmt.targets):
                    assign_rhs = stmt.value
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.target.id == "max_ops":
                assign_rhs = stmt.value
        if assign_rhs is None or not any(isinstance(n, ast.BinOp) for n in ast.walk(assign_rhs)):
            return False, "請寫出操作次數算式（如 50 * (50 * 50 + 50 * 50)），不要直接填死數字 250000！"
        for node in ast.walk(assign_rhs):
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                if node.value > 5000:
                    return False, "請直接用題目上限 50 組成複雜度算式（如 50 * (50 * 50 + 50 * 50)），不要塞入大常數混充算式！"
        ok, sb, err = _run_cell_sandbox(cell["tree"])
        if not ok:
            return False, f"執行時發生錯誤：{err}"
        val = sb.get("max_ops")
        if _is_plain_int(val) and val == 250000:
            return True, "最壞操作次數正確：算式求得 250000！"
        return False, f"max_ops 目前是 {val!r}，預期整數 250000。"

    # 題目檢驗清單：(子單元, 題型, 題目說明, 配分, 觀察變數, 檢驗邏輯)
    test_cases = [
        ("15-6-3", "填空題", "4x4 流量矩陣且各列獨立", 18, (),
         lambda g: _check_q156_3(g)),
        ("15-6-4", "填空題", "同站判定 u == v", 18, (),
         lambda g: _check_q156_4(g)),
        ("15-6-5", "填空題", "超出 1000 的部分乘 2", 18, (),
         lambda g: _check_q156_5(g)),
        ("15-6-7", "填空題", "擂台初值 float('inf')", 18, (),
         lambda g: _check_q156_7(g)),
        ("15-6-8", "填空題", "最壞操作次數的算式", 18, (),
         lambda g: _check_q156_8(g)),
        ("15-6-9", "對拍題", "solve_f606_stream 對筆記本範例與邊界", 10, ("solve_f606_stream",),
         lambda g: _check_solve_traffic(g)),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通流量聚合與階梯計費，考場零 WA！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，同站判定與超額單價清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 15-6：流量（f606） —— 自動評分報告")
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
        "unit": "15-6",
        "unit_title": "流量（f606）",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_15_6.py",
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


if os.environ.get("APCS_MOCK_CHECK_ONLY") != "1":
    auto_grade_unit_15_6()

# ==============================================================================
# 🧪 《PythAPCS123》單元 14-6：人力分配（二次函數極值） —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_14_6.py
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
NOTEBOOK_FILE = "PythAPCS123_14-6_manpower_allocation_apcs_f312.ipynb"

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



def _check_solve_f312(g):
    """14-6-5 對拍：solve_f312(A1, B1, C1, A2, B2, C2, n) 回傳最大總收益。

    測資全部來自筆記本 14.6.5 與 14.6.6 的公開測試資料與已教邊界，不另做隱藏大測資。
    """
    import copy
    import signal
    import threading

    fn = g.get("solve_f312")
    if not callable(fn):
        return False, "找不到解題函式 solve_f312，請在 14.6.5 填空題補齊挖空處 ___ 並點擊播放鍵執行！"

    cases = [
        # 官方範例 1（14.6.5 公開測試資料 1），預期 11
        ((2, -1, 3, 4, -5, 2, 2), 11),
        # 全虧損測資（14.6.5），預期 -41
        ((-1, -1, -10, -2, -3, -20, 3), -41),
        # 極小人力邊界 n = 1（14.6.6 公開測試資料 1），預期 9
        ((1, 2, 3, 3, 2, 1, 1), 9),
        # 對稱均分（14.6.6 公開測試資料 2 的已教形式），預期 -450
        ((-5, 0, -100, -5, 0, -100, 10), -450),
        # 最優解唯一落在 x1 = n 的邊界，預期 -96，差一版 range(n) 會得 -100
        ((1, 0, 0, -1, 0, -100, 2), -96),
        # 最優解唯一落在 x1 = 0 的邊界，預期 -96，漏 x1=0 版 range(1, n+1) 會得 -100
        ((-1, 0, -100, 1, 0, 0, 2), -96),
    ]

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
            hint = (
                "請檢查：range 終點是否含 0 與 n？初始值是否設為 -float('inf')？"
                "兩廠收益都有算進來嗎？回傳值必須是整數 int。"
            )
            return False, (
                f"第一筆不符：輸入 {args}，你的回傳 {got!r}，預期整數 {expect}。{hint}"
            )

    return True, f"六組官方範例與邊界全數通過！最大總收益計算完全正確（最後一組 {got}）。"


def auto_grade_unit_14_6(env=None):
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

    def _run_with_timeout(fn, args):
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
            return True, fn(*call_args)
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

    def _run_cell_sandbox(tree, overrides=None):
        """在乾淨命名空間中執行 AST，並可依 overrides 覆寫頂層變數（含解包賦值）。"""
        mod = copy.deepcopy(tree)
        applied = set()
        if overrides:
            new_body = []
            for stmt in mod.body:
                new_body.append(stmt)
                targets = []
                if isinstance(stmt, ast.Assign):
                    for t in stmt.targets:
                        for sub in ast.walk(t):
                            if isinstance(sub, ast.Name):
                                targets.append(sub.id)
                elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    targets.append(stmt.target.id)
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

    def _has_q61_names(cell):
        all_assigned = set()
        for node in ast.walk(cell["tree"]):
            if isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        all_assigned.add(t.id)
            elif isinstance(node, ast.For) and isinstance(node.target, ast.Name):
                all_assigned.add(node.target.id)
        return (
            "emp_total" in cell["top_names"]
            and {"fac1_num", "fac2_num"} <= all_assigned
            and any(isinstance(n, ast.For) for n in ast.walk(cell["tree"]))
        )

    def _check_q61(g):
        """14-6-1：以 AST 定位含 emp_total、for 迴圈與 fac1_num/fac2_num 之填空格。"""
        import re

        def _has_all_pairs(text, n_val):
            pairs = set()
            for ln in text.splitlines():
                nums = [int(x) for x in re.findall(r"-?\d+", ln)]
                for k in range(len(nums) - 1):
                    pairs.add((nums[k], nums[k + 1]))
            return all((i, n_val - i) in pairs for i in range(n_val + 1))

        cell = _latest_cell(cells, _has_q61_names)
        if cell is None:
            return False, "請在 14.6.1 填空題把兩個 ___ 填好（range 終點填 emp_total + 1，fac2_num 填 emp_total - fac1_num）並點擊播放鍵執行！"
        ok, sb, out = _run_cell_sandbox(cell["tree"])
        if not ok:
            return False, f"執行時發生錯誤：{out}"
        f1 = sb.get("fac1_num")
        f2 = sb.get("fac2_num")
        if f1 == 2 or f2 == 1:
            return False, "差一陷阱！range 終點少填 1，fac1_num 最多只到 2。終點必須是 emp_total + 1 才能含到 emp_total 喔！"
        if f1 != 3 or f2 != 0:
            return False, f"最後一輪 fac1_num={f1!r}、fac2_num={f2!r}，預期 fac1_num=3、fac2_num=0。"
        if not _has_all_pairs(out, 3):
            return False, "請確認迴圈內有正確計算 fac2_num = emp_total - fac1_num 並印出每一組 (fac1_num, fac2_num) 方案！"
        for n_val in (5, 1):
            ok2, sb2, out2 = _run_cell_sandbox(cell["tree"], overrides={"emp_total": n_val})
            if not ok2:
                return False, f"代換 emp_total={n_val} 執行錯誤：{out2}"
            if sb2.get("fac1_num") != n_val or sb2.get("fac2_num") != 0:
                return False, f"當 emp_total={n_val} 時，最後一輪應為 fac1_num={n_val}、fac2_num=0，請勿硬寫常數！"
            if not _has_all_pairs(out2, n_val):
                return False, "請確認迴圈內有正確計算 fac2_num = emp_total - fac1_num 並印出每一組 (fac1_num, fac2_num) 方案！"
        return True, "完美！range 終點與互補關係正確，三組人數測資皆完整涵蓋 0 到 emp_total！"

    def _check_q62(g):
        """14-6-2：工廠二收益公式 profit2。"""
        cell = _latest_cell(cells, lambda c: {"A2", "B2", "C2", "x2", "profit2"} <= c["top_names"])
        if cell is None:
            return False, "請在 14.6.2 填空題把公式補齊（不可留 ___），並點擊播放鍵執行！"
        ok, sb, err = _run_cell_sandbox(cell["tree"])
        if not ok:
            return False, f"執行時發生錯誤：{err}"
        p2 = sb.get("profit2")
        if type(p2) is not int or p2 != 8:
            return False, f"profit2 目前是 {p2!r}，預期是整數 8。檢查三個 ___：二次項要乘 x2 的平方、一次項乘 x2、最後補上常數項 C2！"
        extra_cases = [
            ({"A2": 1, "B2": 2, "C2": 3, "x2": 4}, 27),
            ({"A2": -2, "B2": 3, "C2": -5, "x2": 3}, -14),
            ({"A2": 3, "B2": 0, "C2": -1, "x2": 0}, -1),
        ]
        for ov, expect in extra_cases:
            ok2, sb2, err2 = _run_cell_sandbox(cell["tree"], overrides=ov)
            if not ok2:
                return False, f"代換測資執行錯誤：{err2}"
            got2 = sb2.get("profit2")
            if type(got2) is not int or got2 != expect:
                return False, f"當 {ov} 時 profit2 為 {got2!r}，預期整數 {expect}。請勿硬寫答案！"
        return True, "二次函數收益計算正確：四組係數與人數測資全數通過！"

    def _check_q63(g):
        """14-6-3：各方案總收益清單 total_list = [11, 5, 11]。"""
        cell = _latest_cell(cells, lambda c: {"A1", "B1", "C1", "A2", "B2", "C2", "emp_total", "total_list"} <= c["top_names"])
        if cell is None:
            return False, "請在 14.6.3 填空題把 range 終點與 x2 補齊（不可留 ___），並點擊播放鍵執行！"
        ok, sb, err = _run_cell_sandbox(cell["tree"])
        if not ok:
            return False, f"執行時發生錯誤：{err}"
        tl = sb.get("total_list")
        if tl == [11, 5]:
            return False, "差一陷阱！total_list 目前是 [11, 5]，少算了 x1 = 2 的最後一組。range 終點要是 emp_total + 1！"
        if not (isinstance(tl, list) and tl == [11, 5, 11]):
            return False, f"total_list 目前是 {tl!r}，預期是 [11, 5, 11]。請檢查 range(emp_total + 1) 與 x2 = emp_total - x1！"
        extra_cases = [
            ({"A1": 1, "B1": 2, "C1": 3, "A2": 2, "B2": 1, "C2": 4, "emp_total": 3}, [28, 20, 18, 22]),
            ({"A1": -1, "B1": -1, "C1": -10, "A2": -2, "B2": -3, "C2": -20, "emp_total": 3}, [-57, -46, -41, -42]),
        ]
        for ov, expect in extra_cases:
            ok2, sb2, err2 = _run_cell_sandbox(cell["tree"], overrides=ov)
            if not ok2:
                return False, f"代換測資執行錯誤：{err2}"
            got2 = sb2.get("total_list")
            if not (isinstance(got2, list) and got2 == expect):
                return False, f"代換測資後 total_list 為 {got2!r}，預期 {expect}。請勿硬寫答案！"
        return True, "清單收集正確：三組係數與人數測資皆正確產出各方案總收益（原測資 [11, 5, 11]）！"

    def _check_q64(g):
        """14-6-4：全負數清單的最大值維護 best_val = -85。"""
        cell = _latest_cell(cells, lambda c: {"losses", "best_val"} <= c["top_names"])
        if cell is None:
            return False, "請在 14.6.4 填空題把初始值與 max() 補齊（不可留 ___），並點擊播放鍵執行！"
        ok, sb, err = _run_cell_sandbox(cell["tree"])
        if not ok:
            return False, f"執行時發生錯誤：{err}"
        bv = sb.get("best_val")
        if bv == 0:
            return False, "全負數陷阱！best_val 目前是 0，初始值不能設成 0，請改用 -float('inf')！"
        if bv != -85:
            return False, f"best_val 目前是 {bv!r}，預期是 -85。初始值要設成負無窮大 -float('inf')，再用 max() 逐一更新！"
        extra_cases = [
            ({"losses": [-500, -300, -1000]}, -300),
            ({"losses": [-10, -2, -5]}, -2),
            ({"losses": [-999999]}, -999999),
        ]
        for ov, expect in extra_cases:
            ok2, sb2, err2 = _run_cell_sandbox(cell["tree"], overrides=ov)
            if not ok2:
                return False, f"代換測資執行錯誤：{err2}"
            got2 = sb2.get("best_val")
            if got2 != expect:
                return False, f"當 {ov} 時 best_val 為 {got2!r}，預期 {expect}。請使用 -float('inf') 避免固定下界誤判！"
        return True, "極值維護正確：四組全負數測資全數通過，成功避開初始化為 0 或固定下界的地雷！"

    def _check_q66(g):
        """14-6-6：邊界自我檢驗 audit_boundary(n) 與 is_safe。"""
        fn = g.get("audit_boundary")
        if not callable(fn):
            return False, "找不到 audit_boundary，請在 14.6.6 填空題補齊 range 終點與長度判斷並執行！"
        for n_val, expect in [(0, [0]), (1, [0, 1]), (3, [0, 1, 2, 3]), (5, [0, 1, 2, 3, 4, 5])]:
            ok, got = _run_with_timeout(fn, (n_val,))
            if not ok:
                return False, f"audit_boundary({n_val}) 執行時發生例外：{got}"
            if got != expect:
                return False, f"audit_boundary({n_val}) 回傳 {got!r}，預期 {expect!r}。請檢查 range 終點是否為 n + 1！"

        cell = _latest_cell(cells, lambda c: {"audit_boundary", "tested", "is_safe"} <= c["top_names"])
        if cell is None:
            return False, "找不到包含 audit_boundary、tested、is_safe 的 14.6.6 填空格，請完整執行該格！"
        ok0, sb0, err0 = _run_cell_sandbox(cell["tree"])
        if not ok0:
            return False, f"執行時發生錯誤：{err0}"
        if sb0.get("tested") != [0, 1, 2, 3, 4, 5] or sb0.get("is_safe") is not True:
            return False, f"tested={sb0.get('tested')!r}、is_safe={sb0.get('is_safe')!r}。range 終點與 len 判斷都要含到 n！"
        for ov in [
            {"tested": [0, 1, 2, 3, 4]},
            {"tested": [0, 1, 2, 3, 4, 5, 6]},
            {"tested": [1, 2, 3, 4, 5, 6]},
            {"tested": [0, 1, 2, 3, 5]},
        ]:
            ok2, sb2, err2 = _run_cell_sandbox(cell["tree"], overrides=ov)
            if not ok2:
                return False, f"邊界檢驗覆寫執行錯誤：{err2}"
            if sb2.get("is_safe") is not False:
                return False, f"當 tested={ov['tested']} 時 is_safe 應為 False，請檢查 0 in tested、5 in tested 與 len(tested) == 6！"
        return True, "邊界防守完美：audit_boundary 與 is_safe 長度／端點檢驗全數通過！"

    # 題目檢驗清單：(子單元, 題型, 題目說明, 配分, 觀察變數, 檢驗邏輯)
    test_cases = [
        # ----------------------------------------------------------------------
        # 14-6-1 員工分配列舉：range 終點必須含 emp_total，fac2_num = emp_total - fac1_num (共 18 分)
        # ----------------------------------------------------------------------
        ("14-6-1", "填空題", "員工分配列舉 range 含 emp_total 與互補關係", 18, (),
         lambda g: _check_q61(g)),

        # ----------------------------------------------------------------------
        # 14-6-2 工廠二收益公式：profit2 = 4*(2^2) + (-5)*(2) + 2 = 8 (共 18 分)
        # ----------------------------------------------------------------------
        ("14-6-2", "填空題", "工廠二收益公式 profit2 = 8", 18, ("profit2",),
         lambda g: _check_q62(g)),

        # ----------------------------------------------------------------------
        # 14-6-3 各方案總收益清單：[11, 5, 11] (共 18 分)
        # ----------------------------------------------------------------------
        ("14-6-3", "填空題", "各方案總收益清單 total_list = [11, 5, 11]", 18, ("total_list",),
         lambda g: _check_q63(g)),

        # ----------------------------------------------------------------------
        # 14-6-4 全負數清單的最大值維護：best_val = -85 (共 18 分)
        # ----------------------------------------------------------------------
        ("14-6-4", "填空題", "全負數清單最大值 best_val = -85", 18, ("best_val",),
         lambda g: _check_q64(g)),

        # ----------------------------------------------------------------------
        # 14-6-6 差一陷阱邊界自我檢驗：audit_boundary(5) 含 0 與 5 (共 18 分)
        # ----------------------------------------------------------------------
        ("14-6-6", "填空題", "邊界自我檢驗 audit_boundary 涵蓋 0 與 n", 18, ("tested", "is_safe"),
         lambda g: _check_q66(g)),

        # ----------------------------------------------------------------------
        # 14-6-5 對拍題：完整解題函式 solve_f312 (共 10 分)
        # ----------------------------------------------------------------------
        ("14-6-5", "對拍題", "完整解題函式 solve_f312 對官方範例與邊界", 10, ("solve_f312",),
         lambda g: _check_solve_f312(g)),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通人力分配窮舉與二次函數極值，考場零 WA！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，邊界枚舉與全負數極值初始化扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 14-6：人力分配（二次函數極值） —— 自動評分報告")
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
        "unit": "14-6",
        "unit_title": "人力分配（二次函數極值）",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_14_6.py",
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
    auto_grade_unit_14_6()

# ==============================================================================
# 🧪 《PythAPCS123》單元 14-7：購買力（全距與整數除法） —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_14_7.py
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
NOTEBOOK_FILE = "PythAPCS123_14-7_purchasing_power_apcs_f605.ipynb"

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



def _check_solve_purchasing_power(g):
    """14-7-6 對拍題：解題主函式 solve_f605(n, d, lines) 對官方範例與邊界。

    來自筆記本官方範例與邊界，不另做隱藏大測資。
    """
    import copy
    import signal
    import threading

    fn = g.get("solve_f605")
    if not callable(fn):
        return False, "找不到解題函式 solve_f605，請在 14.7.5 填空題儲存格（cell#24）點擊播放鍵執行！"

    cases = [
        # 官方範例 1：單一商品，價差 6 >= 3，預期 (1, 24)
        ((1, 3, ["24 27 21"]), (1, 24)),
        # 官方範例 2：3 項商品，2 買 1 不買，預期 (2, 86)
        ((3, 4, ["24 33 42", "51 48 60", "77 77 77"]), (2, 86)),
        # 教學範例：兩項商品，一買一不買，預期 (1, 20)
        ((2, 10, ["10 20 30", "10 12 10"]), (1, 20)),
        # 極端邊界測試：兩件皆未達門檻，預期 (0, 0)
        ((2, 20, ["10 15 12", "20 25 22"]), (0, 0)),
        # 剛好等於門檻邊界：價差剛好等於 10，預期 (1, 15)
        ((1, 10, ["10 20 15"]), (1, 15)),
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

        if not (isinstance(got, tuple) and len(got) == 2):
            return False, f"第一筆不符：輸入 {args}，應回傳長度為 2 的元組 (購買件數, 總花費)，實際回傳 {got!r}。"
        if type(got[0]) is not int or type(got[1]) is not int:
            hint = "APCS 考場規定整數除法請使用 // 3（不可使用 / 產生浮點數）！"
            return False, f"第一筆不符：輸入 {args}，回傳 {got!r} 型態不是 (int, int)。{hint}"
        if got != expect:
            hint = "請檢查：價差是否達標（>= d）？是否有使用整數除法（// 3）？"
            return False, f"第一筆不符：輸入 {args}，你的回傳 {got!r}，預期 {expect}。{hint}"

    return True, f"五組官方範例與邊界全數通過！購買件數與總花費計算完全正確（最後一組 {got}）。"


def auto_grade_unit_14_7(env=None):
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

    def _check_q71(g):
        """14-7-1 填空題：全距計算與購買判定 diff = max - min, should_buy = (diff >= d)。"""
        cell = _latest_cell(cells, lambda c: {"d", "prices", "diff", "should_buy"} <= c["top_names"])
        if cell is None:
            return False, "請在 14.7.1 填空題補齊兩個 ___（全距填 prices，判斷填 >=）並點擊播放鍵執行！"
        ok, sb, err = _run_cell_sandbox(cell["tree"])
        if not ok:
            return False, f"執行時發生錯誤：{err}"
        diff = sb.get("diff")
        sb_buy = sb.get("should_buy")
        if type(diff) is not int or diff != 5:
            return False, f"diff 目前是 {diff!r}，預期是整數 5。請檢查 max(prices) - min(prices)！"
        if sb_buy is not True:
            return False, "diff = 5 計算正確，但 should_buy 不是 True。價差剛好等於門檻時也要購買，比較運算子要用 >= 喔！"
        extra_cases = [
            ({"d": 6, "prices": [20, 25, 22]}, 5, False),
            ({"d": 10, "prices": [35, 15, 10]}, 25, True),
            ({"d": 1, "prices": [10, 10, 10]}, 0, False),
            ({"d": 15, "prices": [20, 10, 30]}, 20, True),
        ]
        for ov, exp_d, exp_b in extra_cases:
            ok2, sb2, err2 = _run_cell_sandbox(cell["tree"], overrides=ov)
            if not ok2:
                return False, f"代換測資執行錯誤：{err2}"
            if type(sb2.get("diff")) is not int or sb2.get("diff") != exp_d or sb2.get("should_buy") is not exp_b:
                return False, f"當 {ov} 時得到 diff={sb2.get('diff')!r}, should_buy={sb2.get('should_buy')!r}，預期 ({exp_d}, {exp_b})。請勿硬寫答案！"
        return True, "全距計算與購買判定完全正確：五組門檻測資全數通過！"

    def _check_q72(g):
        """14-7-2 填空題：單行文字轉換為整數串列並計算價差 gap = 25。"""
        cell = _latest_cell(cells, lambda c: {"line", "prices", "gap"} <= c["top_names"])
        if cell is None:
            return False, "請在 14.7.2 填空題補齊兩個 ___（型態填 int，極值填 prices）並點擊播放鍵執行！"
        ok, sb, err = _run_cell_sandbox(cell["tree"])
        if not ok:
            return False, f"執行時發生錯誤：{err}"
        prices = sb.get("prices")
        gap = sb.get("gap")
        if not (isinstance(prices, list) and all(type(x) is int for x in prices) and prices == [10, 35, 15]):
            return False, f"prices 目前是 {prices!r}，請檢查 list(map(int, line.split())) 轉換！"
        if type(gap) is not int or gap != 25:
            return False, f"prices 轉換正確，但 gap 目前是 {gap!r}，預期是整數 25。請檢查 max(prices) - min(prices)！"
        for ov, exp_p, exp_g in [
            ({"line": "24 27 21"}, [24, 27, 21], 6),
            ({"line": "100 50 80"}, [100, 50, 80], 50),
        ]:
            ok2, sb2, err2 = _run_cell_sandbox(cell["tree"], overrides=ov)
            if not ok2:
                return False, f"代換測資執行錯誤：{err2}"
            p2, g2 = sb2.get("prices"), sb2.get("gap")
            if not (isinstance(p2, list) and all(type(x) is int for x in p2) and p2 == exp_p and type(g2) is int and g2 == exp_g):
                return False, f"當 {ov} 時得到 prices={p2!r}, gap={g2!r}，預期 ({exp_p}, {exp_g})。請勿硬寫答案！"
        return True, "串列轉換與極值價差計算正確：三組測資全數通過！"

    def _check_q73(g):
        """14-7-3 填空題：整數除法計算平均購入價 cost = sum(prices) // 3 = 20。"""
        cell = _latest_cell(cells, lambda c: {"prices", "cost"} <= c["top_names"])
        if cell is None:
            return False, "請在 14.7.3 填空題補齊兩個 ___（求和填 prices，除法填 //）並點擊播放鍵執行！"
        ok, sb, err = _run_cell_sandbox(cell["tree"])
        if not ok:
            return False, f"執行時發生錯誤：{err}"
        cost = sb.get("cost")
        if isinstance(cost, float):
            return False, "cost 計算值為浮點數！APCS 考場規定整數除法請使用 // 運算子，不可使用 / 喔！"
        if type(cost) is not int or cost != 20:
            return False, f"cost 目前是 {cost!r}，預期是整數 20。請檢查 sum(prices) // 3！"
        for ov, exp_c in [
            ({"prices": [24, 27, 21]}, 24),
            ({"prices": [10, 10, 11]}, 10),
        ]:
            ok2, sb2, err2 = _run_cell_sandbox(cell["tree"], overrides=ov)
            if not ok2:
                return False, f"代換測資執行錯誤：{err2}"
            c2 = sb2.get("cost")
            if type(c2) is not int or c2 != exp_c:
                return False, f"當 {ov} 時 cost 為 {c2!r}，預期整數 {exp_c}（請用 // 並勿硬寫答案）！"
        return True, "整數除法平均值正確：三組測資全數通過且型態皆為 int！"

    def _check_q74(g):
        """14-7-4 填空題：雙計數器走訪累計 count = 2, cost = 40。"""
        cell = _latest_cell(cells, lambda c: {"d", "items", "count", "cost"} <= c["top_names"])
        if cell is None:
            return False, "請在 14.7.4 填空題補齊四個 ___（初始 0 0，累加 1 與 // 3）並點擊播放鍵執行！"
        ok, sb, err = _run_cell_sandbox(cell["tree"])
        if not ok:
            return False, f"執行時發生錯誤：{err}"
        cnt, cost = sb.get("count"), sb.get("cost")
        if type(cnt) is not int or type(cost) is not int or cnt != 2 or cost != 40:
            return False, f"目前 count={cnt!r}, cost={cost!r}，預期整數 (2, 40)。請檢查初始值、累加 1 與整數除法 // 3！"
        for ov, exp_cnt, exp_cost in [
            ({"d": 4, "items": [[10, 14, 12], [20, 25, 21], [10, 12, 11]]}, 2, 34),
            ({"d": 50, "items": [[10, 20, 15], [30, 40, 35]]}, 0, 0),
        ]:
            ok2, sb2, err2 = _run_cell_sandbox(cell["tree"], overrides=ov)
            if not ok2:
                return False, f"代換測資執行錯誤：{err2}"
            c2, s2 = sb2.get("count"), sb2.get("cost")
            if type(c2) is not int or type(s2) is not int or c2 != exp_cnt or s2 != exp_cost:
                return False, f"當 {ov} 時得到 count={c2!r}, cost={s2!r}，預期整數 ({exp_cnt}, {exp_cost})！"
        return True, "雙計數器模式運作完美：三組測資全數通過！"

    def _check_q75(g):
        """14-7-5 填空題：串流解題函式 solve_f605(n, d, lines) 回傳 (buy_count, total_cost)。"""
        fn = g.get("solve_f605")
        if not callable(fn):
            return False, "找不到解題函式 solve_f605，請在 14.7.5 填空題補齊四個 ___ 並點擊播放鍵執行！"
        cases = [
            ((1, 3, ["24 27 21"]), (1, 24)),
            ((3, 4, ["24 33 42", "51 48 60", "77 77 77"]), (2, 86)),
            ((2, 10, ["10 20 30", "10 12 10"]), (1, 20)),
            ((2, 20, ["10 15 12", "20 25 22"]), (0, 0)),
            ((1, 10, ["10 20 15"]), (1, 15)),
        ]
        for args, expect in cases:
            ok, got = _run_with_timeout(fn, args)
            if not ok:
                return False, f"輸入 {args} 執行時發生例外：{got}"
            if not (isinstance(got, tuple) and len(got) == 2 and type(got[0]) is int and type(got[1]) is int):
                return False, f"輸入 {args} 回傳 {got!r}，應為 (int, int) 元組（請使用 // 3 整數除法）！"
            if got != expect:
                return False, f"輸入 {args} 回傳 {got!r}，預期 {expect!r}。請檢查計數器初始值與 >= d 門檻判斷！"
        return True, "solve_f605 函式五組測資驗證全數通過！正確回傳 (int, int) 元組。"

    # 題目檢驗清單：(子單元, 題型, 題目說明, 配分, 觀察變數, 檢驗邏輯)
    test_cases = [
        # ----------------------------------------------------------------------
        # 14-7-1 全距計算與購買判定：diff = max - min, should_buy = (diff >= d) (共 18 分)
        # ----------------------------------------------------------------------
        ("14-7-1", "填空題", "全距計算與購買判定 diff = max - min, should_buy = (diff >= d)", 18, (),
         lambda g: _check_q71(g)),

        # ----------------------------------------------------------------------
        # 14-7-2 單行轉換與極值價差：prices 轉整數串列，gap = 25 (共 18 分)
        # ----------------------------------------------------------------------
        ("14-7-2", "填空題", "單行文字轉換為整數串列並計算價差 gap = 25", 18, (),
         lambda g: _check_q72(g)),

        # ----------------------------------------------------------------------
        # 14-7-3 整數除法均價：cost = sum(prices) // 3 = 20 (共 18 分)
        # ----------------------------------------------------------------------
        ("14-7-3", "填空題", "整數除法計算平均購入價 cost = sum(prices) // 3 = 20", 18, (),
         lambda g: _check_q73(g)),

        # ----------------------------------------------------------------------
        # 14-7-4 雙計數器模式：count = 2, cost = 40 (共 18 分)
        # ----------------------------------------------------------------------
        ("14-7-4", "填空題", "雙計數器走訪累計 count = 2, cost = 40", 18, (),
         lambda g: _check_q74(g)),

        # ----------------------------------------------------------------------
        # 14-7-5 串流解題函式：solve_f605 回傳 (件數, 花費) (共 18 分)
        # ----------------------------------------------------------------------
        ("14-7-5", "填空題", "串流解題函式 solve_f605 正確回傳 (件數, 花費)", 18, ("solve_f605",),
         lambda g: _check_q75(g)),

        # ----------------------------------------------------------------------
        # 14-7-6 對拍題：solve_f605 對官方範例與邊界 (共 10 分)
        # ----------------------------------------------------------------------
        ("14-7-6", "對拍題", "解題主函式 solve_f605 對官方範例與邊界", 10, ("solve_f605",),
         lambda g: _check_solve_purchasing_power(g)),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通全距門檻與整數除法，考場零 WA！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，購買力邏輯與整數運算清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 14-7：購買力（全距與整數除法） —— 自動評分報告")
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
        "unit": "14-7",
        "unit_title": "購買力（全距與整數除法）",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_14_7.py",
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
    auto_grade_unit_14_7()

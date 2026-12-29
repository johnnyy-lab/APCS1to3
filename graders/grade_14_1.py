# ==============================================================================
# 🧪 《PythAPCS123》單元 14-1：三角形辨別（幾何條件判定） —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_14_1.py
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
NOTEBOOK_FILE = "PythAPCS123_14-1_triangle_classification_apcs_c294.ipynb"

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



def _check_solve_c294(g):
    """14-1-5 對拍：沿用筆記本現有的 my_c294_solver(raw_str)，比對兩行輸出。"""
    import contextlib
    import copy
    import io
    import signal
    import threading

    fn = g.get("my_c294_solver")
    if not callable(fn):
        return False, "找不到解題函式 my_c294_solver，請在 14.1.5 填空題把骨架補齊並點擊播放鍵執行！"

    cases = [
        ("3 4 5", "3 4 5\nRight\n"),
        ("101 100 99", "99 100 101\nAcute\n"),
        ("10 10 100", "10 10 100\nNo\n"),
        ("3 6 4", "3 4 6\nObtuse\n"),
        ("2 3 5", "2 3 5\nNo\n"),
        ("5 2 3", "2 3 5\nNo\n"),
        ("5 5 5", "5 5 5\nAcute\n"),
    ]

    for raw, expect in cases:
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
        buf = io.StringIO()
        try:
            call_args = copy.deepcopy((raw,))
            with contextlib.redirect_stdout(buf):
                fn(*call_args)
            got = buf.getvalue()
        except RecursionError:
            return False, f"輸入 {raw!r} 執行時發生問題：函式執行超出遞迴深度上限，請檢查終止條件"
        except TimeoutError as te:
            return False, f"輸入 {raw!r} 執行時發生問題：{te}"
        except Exception as exc:
            return False, f"輸入 {raw!r} 執行時發生問題：{type(exc).__name__}: {exc}"
        finally:
            if can_alarm:
                try:
                    signal.alarm(0)
                    if old_handler is not None:
                        signal.signal(signal.SIGALRM, old_handler)
                except (ValueError, OSError):
                    pass

        if got != expect:
            return False, (
                f"第一筆不符：輸入 {raw!r}，你的輸出 {got!r}，預期 {expect!r}。"
                "請檢查：輸入有排序嗎？a + b <= c 有含等號嗎？平方和與斜邊平方比對正確嗎？"
            )

    return True, f"七組官方範例與邊界全數通過！（最後一組 {cases[-1][0]!r} -> {got!r}）"


def auto_grade_unit_14_1(env=None):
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

    def _run_with_timeout(fn, args, capture=False):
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
            if capture:
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    fn(*call_args)
                return True, buf.getvalue()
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
        if overrides:
            new_body = []
            applied = set()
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

    def _check_q11(g):
        fn = g.get("validate_triangle_edges")
        if not callable(fn):
            return False, "找不到 validate_triangle_edges，請在 14.1.1 填空題把判斷條件補齊並點擊播放鍵執行！"
        cases = [
            ((3, 4, 5), "Valid"),
            ((1, 2, 7), "No"),
            ((3, 3, 6), "No"),
            ((5, 12, 13), "Valid"),
            ((2, 3, 5), "No"),
            ((10, 10, 20), "No"),
        ]
        for args, expect in cases:
            ok, got = _run_with_timeout(fn, args)
            if not ok:
                return False, f"邊長 {args} 執行時發生問題：{got}"
            if got != expect:
                return False, (
                    f"邊長 {args} 回傳 {got!r}，預期 {expect!r}。"
                    "兩短邊之和不「大於」最長邊時不能圍成三角形，比較符號要含等號（<=）！"
                )
        return True, "三角形形成條件判斷正確：六組範例與共線邊界全數通過！"

    def _check_q12(g):
        fn = g.get("sort_three_sides")
        if not callable(fn):
            return False, "找不到 sort_three_sides，請在 14.1.2 填空題把 sorted() 與解包補齊並點擊播放鍵執行！"
        cases = [
            ((9, 2, 6), (2, 6, 9)),
            ((100, 50, 80), (50, 80, 100)),
            ((3, 2, 1), (1, 2, 3)),
            ((1, 3, 2), (1, 2, 3)),
            ((5, 5, 2), (2, 5, 5)),
        ]
        for args, expect in cases:
            ok, got = _run_with_timeout(fn, args)
            if not ok:
                return False, f"輸入 {args} 執行時發生問題：{got}"
            if not (isinstance(got, tuple) and len(got) == 3 and got == expect):
                return False, (
                    f"輸入 {args} 回傳 {got!r}，預期 {expect!r}。"
                    "要先用 sorted([x, y, z]) 由小到大排，再解包給 a, b, c！"
                )
        return True, "三邊排序正確：sorted() 加解包賦值，五組排列都能拿到 a <= b <= c！"

    def _check_q13(g):
        fn = g.get("determine_shape")
        if not callable(fn):
            return False, "找不到 determine_shape，請在 14.1.3 填空題把平方和判斷補齊並點擊播放鍵執行！"
        cases = [
            ((6, 8, 10), "Right"),
            ((5, 5, 8), "Obtuse"),
            ((7, 7, 7), "Acute"),
            ((3, 4, 5), "Right"),
            ((2, 3, 4), "Obtuse"),
            ((4, 5, 6), "Acute"),
        ]
        for args, expect in cases:
            ok, got = _run_with_timeout(fn, args)
            if not ok:
                return False, f"邊長 {args} 執行時發生問題：{got}"
            if got != expect:
                return False, (
                    f"邊長 {args} 回傳 {got!r}，預期 {expect!r}。"
                    "平方和等於斜邊平方是 Right、小於是 Obtuse、大於是 Acute，三個分支都要顧到！"
                )
        return True, "角型分類正確：直角、鈍角、銳角六組測資全數判斷成功！"

    def _check_q14(g):
        fn = g.get("full_triangle_branching")
        if not callable(fn):
            return False, "找不到 full_triangle_branching，請在 14.1.4 填空題把四分支補齊並點擊播放鍵執行！"
        cases = [
            ((3, 4, 5), "3 4 5\nRight\n"),
            ((2, 2, 5), "2 2 5\nNo\n"),
            ((2, 3, 4), "2 3 4\nObtuse\n"),
            ((4, 5, 6), "4 5 6\nAcute\n"),
            ((2, 3, 5), "2 3 5\nNo\n"),
        ]
        for args, expect in cases:
            ok, got = _run_with_timeout(fn, args, capture=True)
            if not ok:
                return False, f"輸入 {args} 執行時發生問題：{got}"
            if got != expect:
                return False, (
                    f"輸入 {args} 輸出 {got!r}，預期 {expect!r}。"
                    "第一行印排序後三邊（半形空格隔開），第二行要先判斷 No 再判角度，分支順序不能顛倒！"
                )
        return True, "兩行嚴格輸出正確：No 優先攔截，銳角、直角、鈍角與共線邊界全數通過！"

    def _check_q16(g):
        fn = g.get("safe_angle_calculator")
        if not callable(fn):
            return False, "找不到 safe_angle_calculator，請在 14.1.6 填空題把 assert 斷言補齊並點擊播放鍵執行！"
        for args, expect in [((3, 4, 5), "Right"), ((2, 3, 4), "Obtuse"), ((4, 5, 6), "Acute")]:
            ok, got = _run_with_timeout(fn, args)
            if not ok:
                return False, f"合法三角形 {args} 執行時發生問題：{got}"
            if got != expect:
                return False, f"合法三角形 {args} 回傳 {got!r}，預期 {expect!r}，平方和判斷要先確認！"
        for bad_args in [(1, 2, 5), (2, 3, 5)]:
            try:
                fn(*copy.deepcopy(bad_args))
            except AssertionError:
                continue
            except Exception as exc:
                return False, f"非法輸入 {bad_args} 擲出的是 {type(exc).__name__}，預期是 AssertionError！"
            return False, f"非法輸入 {bad_args} 沒有被攔截，請把 assert a + b > c 的斷言補回去！"
        return True, "考場自我防禦到位：合法輸入三種角型皆正確，非法與共線輸入皆被 assert 成功攔截！"

    # 題目檢驗清單：(子單元, 題型, 題目說明, 配分, 觀察變數, 檢驗邏輯)
    test_cases = [
        ("14-1-1", "填空題", "三角形形成條件 validate_triangle_edges 判定 Valid / No", 18, ("validate_triangle_edges",),
         lambda g: _check_q11(g)),
        ("14-1-2", "填空題", "三邊排序 sort_three_sides 由小到大解包", 18, ("sort_three_sides",),
         lambda g: _check_q12(g)),
        ("14-1-3", "填空題", "畢氏定理 determine_shape 分類銳角直角鈍角", 18, ("determine_shape",),
         lambda g: _check_q13(g)),
        ("14-1-4", "填空題", "四分支輸出 full_triangle_branching 兩行嚴格比對", 18, ("full_triangle_branching",),
         lambda g: _check_q14(g)),
        ("14-1-6", "填空題", "邊界斷言 safe_angle_calculator 合法給分類非法攔截", 18, ("safe_angle_calculator",),
         lambda g: _check_q16(g)),
        ("14-1-5", "對拍題", "完整解題函式 my_c294_solver 對官方範例與邊界", 10, ("my_c294_solver",),
         lambda g: _check_solve_c294(g)),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通三角形幾何判定與輸出格式，考場零 WA！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，幾何判定觀念清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 14-1：三角形辨別（幾何條件判定） —— 自動評分報告")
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
        "unit": "14-1",
        "unit_title": "三角形辨別（幾何條件判定）",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_14_1.py",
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
    auto_grade_unit_14_1()

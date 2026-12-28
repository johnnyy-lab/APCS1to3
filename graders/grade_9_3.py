# ==============================================================================
# 🧪 《PythAPCS123》單元 9-3：二維陣列初始化與參照共用致命陷阱 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_9_3.py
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
NOTEBOOK_FILE = "PythAPCS123_9-3_2d_array_initialization_and_reference_pitfall.ipynb"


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


def auto_grade_unit_9_3(env=None):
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

    def _run_cell_sandbox(cell, extra_inputs=None):
        if cell is None:
            return None
        lines = []
        inp_iter = iter(extra_inputs or [])

        def _fake_print(*args, sep=" ", end="\n", **_kwargs):
            lines.append(sep.join(str(a) for a in args) + end)

        def _fake_input(_prompt=""):
            return next(inp_iter)

        sandbox = {"__name__": "__grader_sandbox__", "print": _fake_print}
        if extra_inputs is not None:
            sandbox["input"] = _fake_input
        try:
            exec(compile(cell["tree"], "<cell>", "exec"), sandbox)
        except BaseException:
            return None
        sandbox["_stdout"] = "".join(lines)
        sandbox["_lines"] = [ln for ln in "".join(lines).splitlines() if ln.strip()]
        return sandbox

    def _has_call(tree, name):
        return any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == name
            for node in ast.walk(tree)
        )

    def _rows_independent(mat):
        ids = [id(r) for r in mat]
        return len(ids) == len(set(ids))

    def _is_2d(obj):
        return isinstance(obj, list) and len(obj) >= 1 and all(isinstance(r, list) for r in obj)

    def _has_print_starred(tree):
        return any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "print"
            and any(isinstance(a, ast.Starred) for a in node.args)
            for node in ast.walk(tree)
        )

    def _check_931_demo(g):
        obj = g.get("demo_badgd")
        if _is_2d(obj) and len(obj) == 3 and obj[0][0] == 7 and obj[0] is obj[1]:
            return True, "已執行 9-3-1 範例：重現淺拷貝參照共用慘劇！"
        if _latest_cell(cells, lambda c: "demo_badgd" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-3-1 範例：重現淺拷貝參照共用慘劇！"
        return False, "請先點擊 9-3-1 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_931_fill(g):
        expected = [[0, 0, 99], [0, 0, 99], [0, 0, 99]]
        cell = _latest_cell(cells, lambda c: "trap_grid" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            tg = sb.get("trap_grid") if sb else None
            if tg == expected and tg[0] is tg[1]:
                return True, "trap_grid 參照共用連動填空正確！"
            return False, "請在 9-3-1 填空題補齊索引 2：trap_grid[1][2] = 99！"
        tg = g.get("trap_grid")
        if not cells and tg == expected and tg[0] is tg[1]:
            return True, "trap_grid 參照共用連動填空正確！"
        return False, "請在 9-3-1 填空題完成 trap_grid 並執行！"

    def _check_931_prac(_g):
        cell = _latest_cell(cells, lambda c: "trp_mat" in c["top_names"] and _has_call(c["tree"], "print"))
        sb = _run_cell_sandbox(cell)
        tm = sb.get("trp_mat") if sb else None
        if (
            tm is not None
            and _is_2d(tm)
            and len(tm) == 2
            and tm[0] is tm[1]
            and any(v != 0 for v in tm[1])
            and str(tm[1]) in sb["_stdout"]
        ):
            return True, "trp_mat 乘法參照共用驗證與輸出正確！"
        return False, "請用 [[0]*3]*2 建立 trp_mat，修改第 0 列元素後印出 trp_mat[1]！"

    def _check_931_chal(_g):
        cell = _latest_cell(cells, lambda c: "trap" in c["top_names"] and _has_call(c["tree"], "print"))
        sb = _run_cell_sandbox(cell)
        tp = sb.get("trap") if sb else None
        if tp is not None and _is_2d(tp) and len(tp) >= 4 and tp[3][0] == 15 and "15" in sb["_stdout"]:
            return True, "trap[3][0] 連動預測與驗證輸出正確（15）！"
        return False, "請對 trap = [[10, 20]] * 4 執行 trap[0][0] += 5，並印出 trap[3][0]！"

    def _check_932_demo(g):
        obj = g.get("demo_gd_gd")
        if _is_2d(obj) and len(obj) == 3 and obj[0][0] == 7 and obj[1][0] == 0:
            return True, "已執行 9-3-2 範例：列表生成式獨立初始化！"
        if _latest_cell(cells, lambda c: "demo_gd_gd" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-3-2 範例：列表生成式獨立初始化！"
        return False, "請先點擊 9-3-2 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_932_fill(g):
        expected = [[0, 0], [0, 0], [0, 88]]
        cell = _latest_cell(cells, lambda c: "gd093" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            gd = sb.get("gd093") if sb else None
            if gd == expected and _rows_independent(gd):
                return True, "gd093 列表生成式獨立初始化填空正確！"
            return False, "請在 9-3-2 填空題補齊 range(R) 完成獨立初始化！"
        gd = g.get("gd093")
        if not cells and gd == expected and _rows_independent(gd):
            return True, "gd093 列表生成式獨立初始化填空正確！"
        return False, "請在 9-3-2 填空題完成 gd093 並執行！"

    def _check_932_prac(_g):
        cell = _latest_cell(cells, lambda c: "gd7" in c["top_names"] and _has_call(c["tree"], "print"))
        sb = _run_cell_sandbox(cell)
        gd = sb.get("gd7") if sb else None
        if gd is None or not _is_2d(gd) or not _rows_independent(gd):
            return False, "請用列表生成式建立獨立全 0 陣列 gd7，修改單點並印出所有列！"
        non_zero = sum(1 for row in gd for v in row if v != 0)
        if non_zero == 1 and all(str(row) in sb["_stdout"] for row in gd):
            return True, "獨立全 0 網格 gd7 單點修改與驗證輸出正確！"
        return False, "請確認只修改一格（其餘保持 0），各列記憶體獨立並印出每一列！"

    def _check_932_chal(_g):
        def _pred(c):
            return (
                _has_print_starred(c["tree"])
                and "visited" not in c["top_names"]
                and "chck" not in c["top_names"]
                and "r+c" not in c["clean"]
                and "c+r" not in c["clean"]
                and "r*c" not in c["clean"]
                and "c*r" not in c["clean"]
            )
        for cell in reversed(cells):
            if cell["is_demo"] or not _pred(cell):
                continue
            sb = _run_cell_sandbox(cell)
            if sb is None:
                sb = _run_cell_sandbox(cell, extra_inputs=["3 4", "3", "4"])
            if sb is None:
                sb = _run_cell_sandbox(cell, extra_inputs=["3", "4"])
            if sb is None or not sb["_lines"]:
                continue
            mats = [v for k, v in sb.items() if not k.startswith("_") and _is_2d(v) and len(v) >= 2 and len(v[0]) >= 2 and all(isinstance(e, int) and not isinstance(e, bool) for r in v for e in r)]
            for m in mats:
                if not _rows_independent(m):
                    continue
                r_cnt = len(m)
                ok_corners = (m[0][0] == 1 and m[0][-1] == 1 and m[-1][0] == 1 and m[-1][-1] == 1)
                ones = sum(1 for row in m for v in row if v == 1)
                zeros = sum(1 for row in m for v in row if v == 0)
                if ok_corners and ones == 4 and zeros == r_cnt * len(m[0]) - 4 and len(sb["_lines"]) >= r_cnt:
                    return True, "動態全 0 矩陣四角設 1 與解包輸出正確！"
        return False, "請在 9-3-2 挑戰題初始化 R x C 獨立全 0 矩陣，僅四個角落設為 1 並解包印出！"

    def _check_933_demo(g):
        b = g.get("demo_b093")
        gd = g.get("demo_gd0")
        if _is_2d(b) and _is_2d(gd) and b[0] is b[1] and gd[0] is not gd[1]:
            return True, "已執行 9-3-3 範例：記憶體位址 id() 科學實測！"
        if _latest_cell(cells, lambda c: "demo_b093" in c["top_names"] and "demo_gd0" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-3-3 範例：記憶體位址 id() 科學實測！"
        return False, "請先點擊 9-3-3 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_933_fill(g):
        cell = _latest_cell(cells, lambda c: "my_grid" in c["top_names"] and "indp" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            mg = sb.get("my_grid") if sb else None
            if (
                sb is not None
                and _is_2d(mg)
                and sb.get("indp") is True
                and sb.get("addr_0") == id(mg[0])
                and sb.get("addr_1") == id(mg[1])
                and cell["src"].count("id(") >= 2
            ):
                return True, "id() 比對兩列記憶體位址獨立性填空正確！"
            return False, "請在 9-3-3 填空題填入 id 完成 addr_1 = id(my_grid[1])！"
        mg = g.get("my_grid")
        if not cells and _is_2d(mg) and g.get("indp") is True and g.get("addr_0") == id(mg[0]) and g.get("addr_1") == id(mg[1]):
            return True, "id() 比對兩列記憶體位址獨立性填空正確！"
        return False, "請在 9-3-3 填空題完成 id() 比對並執行！"

    def _check_933_prac(_g):
        cell = _latest_cell(cells, lambda c: "test_grid" in c["top_names"] and _has_call(c["tree"], "print"))
        if cell is None:
            return False, "請在 9-3-3 練習題使用 is 運算子判斷 test_grid[0] 與 test_grid[1] 是否共用參照！"
        has_is = any(isinstance(op, (ast.Is, ast.IsNot)) for node in ast.walk(cell["tree"]) if isinstance(node, ast.Compare) for op in node.ops)
        sb = _run_cell_sandbox(cell)
        if not has_is or sb is None or not _is_2d(sb.get("test_grid")) or len(sb["test_grid"]) < 2:
            return False, "請使用 is 運算子比對 test_grid[0] is test_grid[1]！"
        tg = sb["test_grid"]
        expected = "警告: 參照共用" if (tg[0] is tg[1]) else "安全: 記憶體獨立"
        if expected in sb["_stdout"] and "警告: 參照共用" in cell["src"] and "安全: 記憶體獨立" in cell["src"]:
            return True, f"is 運算子參照共用偵測正確（{expected}）！"
        return False, f"請確認兩分支文字完整，且本次輸出為「{expected}」！"

    def _check_933_chal(_g):
        def _pred(c):
            if not _has_call(c["tree"], "print") or not _has_call(c["tree"], "range"):
                return False
            has_cmp = any(isinstance(op, (ast.Is, ast.IsNot, ast.Eq, ast.NotEq)) for node in ast.walk(c["tree"]) if isinstance(node, ast.Compare) for op in node.ops)
            return has_cmp and "全網格安全" in c["src"]
        cell = _latest_cell(cells, _pred)
        sb = _run_cell_sandbox(cell)
        if sb is None:
            return False, "請在 9-3-3 挑戰題用迴圈巡檢相鄰列 id，輸出「全網格安全: True」或「False」！"
        if "全網格安全: True" in sb["_stdout"] or "全網格安全: False" in sb["_stdout"]:
            return True, "相鄰列記憶體獨立性巡檢正確！"
        return False, "請確認輸出包含「全網格安全: True」或「全網格安全: False」！"

    def _check_934_demo(g):
        v = g.get("demo_v093")
        cnv = g.get("demo_cnvs")
        if _is_2d(v) and _is_2d(cnv) and v[0][0] is True and cnv[0][3] == "*":
            return True, "已執行 9-3-4 範例：布林拜訪矩陣與符號畫布！"
        if _latest_cell(cells, lambda c: "demo_v093" in c["top_names"] and "demo_cnvs" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-3-4 範例：布林拜訪矩陣與符號畫布！"
        return False, "請先點擊 9-3-4 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_934_fill(_g):
        cell = _latest_cell(cells, lambda c: "visited" in c["top_names"] and "[1][3]" in c["clean"])
        sb = _run_cell_sandbox(cell)
        vis = sb.get("visited") if sb else None
        expected = [[False, False, False, False], [False, False, False, True]]
        if vis == expected and _rows_independent(vis):
            return True, "visited 布林拜訪矩陣初始化填空正確！"
        return False, "請在 9-3-4 填空題補齊 False 與 True，建立 2x4 visited 並標記 (1,3)！"

    def _check_934_prac(_g):
        cell = _latest_cell(cells, lambda c: "gd8" in c["top_names"] and _has_call(c["tree"], "print"))
        sb = _run_cell_sandbox(cell)
        gd = sb.get("gd8") if sb else None
        if gd is None or not _is_2d(gd) or len(gd) != 3 or len(gd[0]) != 3 or not _rows_independent(gd):
            return False, "請在 9-3-4 練習題建立 3x3 獨立字元陣列 gd8 並以 \"\".join(row) 印出！"
        lines = [ln.strip() for ln in sb["_lines"]]
        if lines in (["O..", ".O.", "..O"], ["X.X", "...", "X.X"]):
            return True, "3x3 字元畫布 gd8 修改與緊密輸出正確！"
        return False, "請確認對角線改為 \"O\"（或四角改為 \"X\"）並以 \"\".join(row) 印出 3 列！"

    def _check_934_chal(_g):
        def _pred(c):
            return "visited" in c["top_names"] and "[1][3]" not in c["clean"] and "4" in c["src"] and "5" in c["src"]
        cell = _latest_cell(cells, _pred)
        sb = _run_cell_sandbox(cell)
        vis = sb.get("visited") if sb else None
        if (
            vis is None
            or not _is_2d(vis)
            or len(vis) != 4
            or len(vis[0]) != 5
            or not _rows_independent(vis)
        ):
            return False, "請在 9-3-4 挑戰題建立 4x5 獨立布林陣列 visited，外圍設 True、內部維持 False！"
        outer_ok = all(
            vis[r][c] is (r in (0, 3) or c in (0, 4))
            for r in range(4)
            for c in range(5)
        )
        if outer_ok and len(sb["_lines"]) >= 4:
            return True, "4x5 布林陣列外圍邊界封閉標記與輸出正確！"
        return False, "請確認外圍一圈 14 格全為 True、內部 6 格全為 False，並解包印出！"

    def _check_935_demo(g):
        if g.get("demo_gd093") == [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 11, 12]]:
            return True, "已執行 9-3-5 範例：1 到 12 連續編號規律網格！"
        if _latest_cell(cells, lambda c: "demo_gd093" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-3-5 範例：1 到 12 連續編號規律網格！"
        return False, "請先點擊 9-3-5 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_935_fill(g):
        expected = [[0, 1, 0], [1, 0, 1], [0, 1, 0]]
        cell = _latest_cell(cells, lambda c: "chck" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if sb is not None and sb.get("chck") == expected:
                return True, "黑白棋盤交錯公式 chck 填空正確！"
            return False, "請在 9-3-5 填空題填入 2：[[(r + c) % 2 for c in range(N093)] for r in range(N093)]！"
        if not cells and g.get("chck") == expected:
            return True, "黑白棋盤交錯公式 chck 填空正確！"
        return False, "請在 9-3-5 填空題完成 chck 宣告並執行！"

    def _check_935_prac(_g):
        excluded = {
            "chck", "visited", "trap_grid", "trp_mat", "gd093",
            "gd7", "gd8", "my_grid", "test_grid", "base_grid",
            "bckp_gd", "src", "maze_copy",
        }
        def _pred(c):
            if not _has_call(c["tree"], "print"):
                return False
            if c["top_names"] & excluded:
                return False
            has_loop = any(isinstance(n, (ast.ListComp, ast.For)) for n in ast.walk(c["tree"]))
            has_mult = any(isinstance(n, ast.Mult) for n in ast.walk(c["tree"]))
            return has_loop and has_mult
        cell = _latest_cell(cells, _pred)
        sb = _run_cell_sandbox(cell)
        if sb is None or not sb["_lines"]:
            return False, "請在 9-3-5 練習題用列表生成式建立 r * c 乘積矩陣並解包印出！"
        mats = [v for k, v in sb.items() if not k.startswith("_") and _is_2d(v) and _rows_independent(v) and all(isinstance(e, int) and not isinstance(e, bool) for r in v for e in r)]
        for gd in mats:
            r_cnt, c_cnt = len(gd), len(gd[0])
            expected = [[r * c for c in range(c_cnt)] for r in range(r_cnt)]
            expected_lines = [" ".join(str(v) for v in row) for row in expected]
            if gd == expected and [ln.strip() for ln in sb["_lines"]] == expected_lines:
                return True, f"r * c 乘積矩陣（{r_cnt}x{c_cnt}）建立與解包輸出正確！"
        return False, "請確認每格值為 r * c，並以 print(*row) 解包印出每一列！"

    def _check_935_chal(_g):
        def _pred(c):
            if not _has_print_starred(c["tree"]):
                return False
            if c["top_names"] & {"gd9", "chck", "visited"}:
                return False
            has_add = any(isinstance(n, ast.Add) for n in ast.walk(c["tree"]))
            return has_add
        cell = _latest_cell(cells, _pred)
        sb = _run_cell_sandbox(cell)
        if sb is None or not sb["_lines"]:
            return False, "請在 9-3-5 挑戰題用列表生成式建立 N x N 座標和矩陣（r + c）並解包印出！"
        mats = [v for k, v in sb.items() if not k.startswith("_") and _is_2d(v) and len(v) >= 2 and len(v) == len(v[0])]
        for m in mats:
            n_sz = len(m)
            expected = [[r + c for c in range(n_sz)] for r in range(n_sz)]
            if m == expected and _rows_independent(m) and len(sb["_lines"]) >= n_sz:
                return True, f"{n_sz}x{n_sz} 座標和矩陣（r + c）建立與解包輸出正確！"
        return False, "請確認矩陣尺寸為 N x N 且每格值為 r + c！"

    def _check_936_demo(g):
        o = g.get("demo_o093")
        dp = g.get("demo_dp")
        if o == [[1, 2], [3, 4]] and dp == [[888, 2], [3, 4]]:
            return True, "已執行 9-3-6 範例：淺拷貝 vs 獨立深拷貝對比！"
        if _latest_cell(cells, lambda c: "demo_dp" in c["top_names"], include_demo=True) is not None:
            return True, "已執行 9-3-6 範例：淺拷貝 vs 獨立深拷貝對比！"
        return False, "請先點擊 9-3-6 範例儲存格的 ▶ 播放鍵執行一次！"

    def _check_936_fill(g):
        cell = _latest_cell(cells, lambda c: "bckp_gd" in c["top_names"])
        if cell is not None:
            sb = _run_cell_sandbox(cell)
            if (
                sb is not None
                and sb.get("bckp_gd") == [[9999, 20], [30, 40]]
                and sb.get("base_grid") == [[10, 20], [30, 40]]
                and sb["bckp_gd"][0] is not sb["base_grid"][0]
            ):
                return True, "切片深拷貝 bckp_gd 填空正確！"
            return False, "請在 9-3-6 填空題填入切片冒號 : 完成 [row[:] for row in base_grid]！"
        if not cells and g.get("bckp_gd") == [[9999, 20], [30, 40]] and g.get("base_grid") == [[10, 20], [30, 40]]:
            return True, "切片深拷貝 bckp_gd 填空正確！"
        return False, "請在 9-3-6 填空題完成 bckp_gd 深拷貝並執行！"

    def _check_936_prac(_g):
        cell = _latest_cell(cells, lambda c: "src" in c["top_names"] and "dst" in c["top_names"])
        sb = _run_cell_sandbox(cell)
        src = sb.get("src") if sb else None
        dst = sb.get("dst") if sb else None
        if not (_is_2d(src) and _is_2d(dst) and len(src) == len(dst)):
            return False, "請在 9-3-6 練習題用 [row[:] for row in src] 深拷貝建立獨立副本 dst！"
        indep = all(dst[i] is not src[i] for i in range(len(src)))
        if indep and dst != src and (str(src[1]) in sb["_stdout"] or str(src[0]) in sb["_stdout"]):
            return True, "深拷貝獨立副本 dst 修改且 src 未被污染！"
        return False, "請確認 dst 與 src 每一列記憶體獨立（不可用 src.copy()），修改 dst 後印出原始 src 的列！"

    def _check_936_chal(_g):
        cell = _latest_cell(cells, lambda c: "maze_copy" in c["top_names"] and _has_call(c["tree"], "print"))
        sb = _run_cell_sandbox(cell)
        mz = sb.get("maze") if sb else None
        mc = sb.get("maze_copy") if sb else None
        if (
            _is_2d(mz)
            and _is_2d(mc)
            and len(mz) == len(mc)
            and all(mc[i] is not mz[i] for i in range(len(mz)))
            and mz == [["S", "."], [".", "E"]]
            and mc == [["*", "."], [".", "*"]]
        ):
            return True, "迷宮深拷貝 maze_copy 與 'S'/'E' 替換為 '*' 正確！"
        return False, "請確認深拷貝 maze 至 maze_copy，在 maze_copy 將 \"S\" 與 \"E\" 改為 \"*\"，並保持 maze 原樣！"

    # 題目檢驗清單：v2 新制 24 題（範例 25 + 填空 25 + 練習 25 + 挑戰 25 = 100）
    test_cases = [
        # 9-3-1 (5/5/5/5 = 20)
        ("9-3-1", "範例題", "執行範例：重現淺拷貝參照慘劇 (demo_badgd)", 5, ("demo_badgd",), _check_931_demo),
        ("9-3-1", "填空題", "觀察 trap_grid 參照連動現象", 5, ("trap_grid",), _check_931_fill),
        ("9-3-1", "練習題", "乘法建立 2x3 trp_mat 並修改驗證", 5, ("trp_mat",), _check_931_prac),
        ("9-3-1", "挑戰題", "預測 trap[3][0] 連動數值", 5, ("trap",), _check_931_chal),

        # 9-3-2 (4/4/4/4 = 16)
        ("9-3-2", "範例題", "執行範例：列表生成式獨立初始化 (demo_gd_gd)", 4, ("demo_gd_gd",), _check_932_demo),
        ("9-3-2", "填空題", "獨立建立 3x2 全 0 陣列 gd093", 4, ("gd093",), _check_932_fill),
        ("9-3-2", "練習題", "建立獨立全 0 陣列 gd7 並修改單點", 4, ("gd7",), _check_932_prac),
        ("9-3-2", "挑戰題", "動態建立 R x C 全 0 陣列並四角設 1", 4, (), _check_932_chal),

        # 9-3-3 (4/4/4/4 = 16)
        ("9-3-3", "範例題", "執行範例：id() 位址實測 (demo_b093, demo_gd0)", 4, ("demo_b093", "demo_gd0"), _check_933_demo),
        ("9-3-3", "填空題", "使用 id() 比對兩列位址 addr_0, addr_1", 4, ("addr_0", "addr_1", "indp"), _check_933_fill),
        ("9-3-3", "練習題", "使用 is 判斷 test_grid 兩列參照", 4, ("test_grid",), _check_933_prac),
        ("9-3-3", "挑戰題", "迴圈巡檢所有相鄰列獨立性", 4, (), _check_933_chal),

        # 9-3-4 (4/4/4/4 = 16)
        ("9-3-4", "範例題", "執行範例：布林與畫布地圖 (demo_v093, demo_cnvs)", 4, ("demo_v093", "demo_cnvs"), _check_934_demo),
        ("9-3-4", "填空題", "初始化 2x4 布林拜訪矩陣 visited", 4, (), _check_934_fill),
        ("9-3-4", "練習題", "3x3 字元畫布 gd8 修改對角線並輸出", 4, ("gd8",), _check_934_prac),
        ("9-3-4", "挑戰題", "4x5 布林陣列外圍一圈設為 True", 4, (), _check_934_chal),

        # 9-3-5 (4/4/4/4 = 16)
        ("9-3-5", "範例題", "執行範例：規律網格生成 (demo_gd093)", 4, ("demo_gd093",), _check_935_demo),
        ("9-3-5", "填空題", "棋盤交錯網格公式 chck", 4, ("chck",), _check_935_fill),
        ("9-3-5", "練習題", "建立 r * c 乘積矩陣並解包印出", 4, (), _check_935_prac),
        ("9-3-5", "挑戰題", "NxN 座標和矩陣 r + c 並解包印出", 4, (), _check_935_chal),

        # 9-3-6 (4/4/4/4 = 16)
        ("9-3-6", "範例題", "執行範例：淺拷貝 vs 獨立深拷貝 (demo_dp)", 4, ("demo_dp",), _check_936_demo),
        ("9-3-6", "填空題", "切片深拷貝建立 bckp_gd", 4, ("bckp_gd",), _check_936_fill),
        ("9-3-6", "練習題", "深拷貝 src 至 dst 並修改驗證獨立性", 4, ("src", "dst"), _check_936_prac),
        ("9-3-6", "挑戰題", "深拷貝迷宮 maze_copy 並替換 'S' 與 'E'", 4, ("maze_copy",), _check_936_chal),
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
        badge = '🏆 完美滿分！你已經徹底攻克二維陣列核心技術，具備 APCS 實戰高手水準！'
    elif total_score >= 80:
        badge = '🌟 優秀！觀念掌握非常扎實，稍微細心檢查即可登峰造極！'
    elif total_score >= 60:
        badge = '👍 及格！基本概念已建立，建議複習未通過的題目加強熟悉度！'
    else:
        badge = '💪 請再接再厲！建議回到上方微型階梯逐題操作並執行程式碼！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 9-3：二維陣列初始化與參照共用致命陷阱 —— 自動評分報告")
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
        for line in lines:
            print(line)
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

    log_data = {
        "unit": "9-3",
        "unit_title": "二維陣列初始化與參照共用致命陷阱",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_9_3.py",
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
auto_grade_unit_9_3()
